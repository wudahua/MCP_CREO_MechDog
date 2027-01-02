# MCP_CREO_MechDog 0.153.0

上一版本：0.152.0（提交 `e2a9f1ebdab9bef40a5e829bb7b10521d6f886c5`）。本版 **0.153.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-295`、`FEAT-296`。

- creo_inspect_stl 新增默认关闭的 diagnose_mesh=true 独立诊断模式，单次顺序读取并统计精确顶点、共边连通域、零面积面、开放边、非流形边、绕向冲突与边界环；上限 100 万面 / 75 万顶点 / 160 万边，边界图超 5 万条标记 skipped_limit 不返回假零值。与分页、特征识别及单位换算互斥，仍支持 expected_sha256。
- 新增只读 Python 函数 classify_boundary，对有序边界点列区分开链、近似平面环、空间环与不确定环，仅首尾精确相同判环，不推断孔语义、不自动封口。
- 新增只读函数 build_section_loft_plan，从 2–6 层已配准同向同采样的平行单环截面生成共用简化索引的折线草绘与 loft_args，校验方向、自交、弦差及段数预算并抽查中间层塌缩/扭转；首层移至 Z=0，端盖为人工端盖，需人工复核后再显式调用 creo_new_loft_part。
- 未新增 MCP 工具，未改原生执行器与 CrossCAD-IR 契约。PR #48、#49 附合成件与 Creo 10 实机记录（其中 #49 含原生放样改参保存重载验证）；本次集成复核离线测试未复跑实机，未验证真实生产件与其他 Creo 版本。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.153.0.md)。
