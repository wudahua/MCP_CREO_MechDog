# MCP_CREO_MechDog 0.111.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：`0.110.0`

## 本版亮点（Phase 3 工程域深化）

1. **变半径圆角与边界过渡控制（`FEAT-040`）**：`round` / `creo_round` 新增 `variable_radii`（多点参数 `t∈[0,1]` 与 `radius>0`）及 `transitions`，原生 `native/generic_round.cpp` 自动沿目标边采样基准点并写入 `PRO_ROUND_TYPE_VARIABLE` 元素树。Creo 10 实测 R2→R6→R2 变半径圆角平滑落地（`ΔV=-297.32 mm³`）。
2. **工程图剖视图、局部放大图与装配自动 BOM（`FEAT-013`）**：`drawing_model` 支持装配体入图，`drawing_view`/`drawing_projection` 新增 `section`（`ProXSectionPlanarCreate` + `ProDrawingView2DSectionSet`）与 `detail`（`ProDrawingViewDetailCreate`），`drawing_table` 新增 `bom_model` 递归汇总装配 BOM 明细表并支持 PDF 导出预览。
3. **大装配同源零件冻结快照复用与重载零漂移（`FEAT-124`）**：`assemble_component` 新增 `reuse_snapshot=true` 默认按 `(source_model_id, revision)` 复用同源冻结快照，10 实例装配耗时 `5.89 s`；`reload_components` 对同源组件去重重载并校验位姿零漂移（`V=10000→15000 mm³`）。
4. **钣金角部让空与复杂折边下游切除（`FEAT-119`）**：`sheetmetal_flange` / `sheetmetal_flange_profile` 新增 `corner_relief`（`PRO_E_SMT_CORNER_RELIEF`），通过首壁→双相邻折边+角部让空+斜接切口→下游拉伸切除→展平/折回全链路验证（`V=13265.91 mm³`）。
5. **SDK 实机边界固化（`FEAT-123` / `FEAT-032`）**：按 `ProThread.h` 与 `ProPattern.h` 完成原生代码补齐与 Creo 10 实机探针；两项在 Creo 10 再生阶段均被内核置 `status=6`（`unregenerated`），按 Fail-Closed 原则保持门控（螺纹孔请使用 `hole(standard=...)`，曲线阵列请使用 `curve_array_extrude`）。

## 升级提示

- 本版本包含 C++ 原生执行器改动（已重编 `build/creo_worker.exe`），升级后需重新编译原生执行器并重启 MCP 服务以加载新二进制。
- 完整验收记录见 [RELEASE-0.111.0.md](../validation/RELEASE-0.111.0.md)；全量单元测试通过，Creo 10 实机专项 4/4 与公开黑盒 17/17 通过。
