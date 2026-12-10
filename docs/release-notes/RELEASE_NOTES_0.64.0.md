# MCP_CREO_MechDog 0.64.0

2026-12-10 MINOR，公开工具 123，内置种子 12 枚。上一版本：0.63.0。

## 新增能力与改进内容

### 一、C++ 执行入口状态守卫与防崩溃（FEAT-139）

- 新增 `native/operation_guard.h` / `native/operation_guard.cpp` 并接入 `generic_run.cpp`、`drawing.cpp`、`worker.cpp`：
  - **进程级互斥执行锁**：Win32 Named Mutex 按会话/构建目录隔离加锁，支持接管异常遗留锁，并发抢占直接返回 `ERR_EXECUTION_LOCKED`。
  - **草绘挂起态拦截**：通过官方 SDK `ProModeCurrentGet` 检测 `PRO_MODE_SKETCHER`，在触碰任何模型前返回 `ERR_SKETCH_ACTIVE`。
  - **活跃模型与句柄校验**：每步特征执行前校验目标句柄与模型类型（`ERR_NO_ACTIVE_MODEL` / `ERR_WRONG_MODEL_TYPE` / `ERR_MODEL_HANDLE_INVALID`）。
  - **前置拒绝保护**：Python 侧规范化 `guard` 回执，凡未触碰模型的前置拒绝自动标注 `model_unchanged=true`，健康模型维持 `ready` 且不递增 `revision`。[FEAT-139](../work-items/FEAT-139.md)

### 二、批量 Feature Graph JSON IR 与 C++ 语义选面（FEAT-140）

- **独立批量 IR 工具 `creo_execute_ir`**：新增 `src/creo_mechdog/contracts/creo-feature-ir.schema.json`（`creo-ir/1.0`，固定 `mm`/`deg`）与确定性离线编译器 `ir_compiler.py`；非法 IR 在触碰 Creo 前拒绝（`native_called=false`），合法 IR 确定性 lowering 至现有原生 `operations` 队列。
- **C++ `ProGeomitem` 语义解析器 `semantic_ref`**：新增 `native/semantic_geom_resolver.h` / `native/semantic_geom_resolver.cpp` 并接入 `generic_refs.cpp`；支持基于坐标包围盒（`bbox_mm`）、法向量（`normal`）、邻接面法向多重集合（`adjacent_normals`）与曲线/边长度（`length_mm` / `length_range_mm`）解析 `PRO_SURFACE`/`PRO_EDGE`/`PRO_CURVE`，严格输出 `RESOLVED` / `AMBIGUOUS` / `UNRESOLVED` 三态，多候选歧义时明确拒绝、绝不按顺序猜测。[FEAT-140](../work-items/FEAT-140.md)

### 三、复杂自由曲面工艺配方懒加载与 System Prompt 精简（DEV-124）

- 新增独立配方目录 `src/creo_mechdog/recipes/`（`boundary_blend.md`、`variable_section_sweep.md`、`surface_trim_merge.md`、`solid_blend_and_seeds.md`、`ir_and_semantic_refs.md` + `index.json`）与白名单加载器 `recipe_loader.py`。
- 新增只读工具 `creo_get_recipe(topic)` 并暴露 MCP Resource `creo://recipes/{topic}`，按需加载边界混合、扫掠/可变截面曲面、修剪合并与批量 IR 规则；精简 `server.py` 默认 `instructions` 与 `creo_surface_loft`/`creo_surface_trim`/`creo_redefine_solidify_body`/`creo_sweep`/`creo_loft`/`creo_new_loft_part` 工具描述。[DEV-124](../work-items/DEV-124.md)

## 升级与适用范围

本版包含原生 C++ 新增编译单元（`native/operation_guard.cpp`、`native/semantic_geom_resolver.cpp`）与入口改动，从 0.63.0 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数由 121 增至 123（新增 `creo_execute_ir`、`creo_get_recipe`）。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过离线门禁、全量单元测试与 Creo 10 实机验收；Creo 9 / Creo 12.4 实机与 GUI 手动草绘态交互复核仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.64.0.md)
