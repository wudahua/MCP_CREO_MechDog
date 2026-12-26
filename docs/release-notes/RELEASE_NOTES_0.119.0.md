# MCP_CREO_MechDog 0.119.0 版本说明

发布日期：2026-12-26 · 版本类型：MINOR · 上一版本：0.118.0

## 本版亮点（PLAN.md V2 阶段 3B/4B/4C 严格闭环与 2026-12-26 反馈修复）

本版为**纯 Python / Skill / 文档与测试变更，无 C++ 原生源码变更，无需重编 `creo_worker.exe`**；公开工具仍为 130 个，默认工具面维持 `compact=20`，内置种子 12 枚。

1. **阶段 3B · 严格预检、局部检查与跨入口一致验收（`FEAT-257` / `BUG-369`）**：
   - `creo-analysis/1` 预检强制按 UTF-8 字节计量 16 MiB 并输出分文档 `per_document_bytes`；忽略 A 端缓存 `status`，重算摘要后严格核验 `requirements`、禁止外部路径（只允许 `source.doc_key`）、未授权近似及必要源基准（实体 `volume_m3` / 纯曲面 `surface_area_m2`），并对装配全树叶件与子装配执行递归编译预检。
   - 自动派生并核验局部 `checks[]`（孔柱面中心/半径/贯通、板厚、停止面、曲面边界/面组开放状态、装配实例数），清空 `checks[]` 无法绕过必检项。
   - 统一六态优先级：**明确失败 > 证据缺失（`built_unverified`）> `geometry_verified`**；纯曲面 `volume` 标为 `NOT_APPLICABLE` 并支持从 Creo `quilts[]` 补齐基准与校验开闭状态；CLI `verify` 新增 `--job-receipt` / `--expected-model-id` / `--expected-revision` 并输出独立报告 `creo-verification-report/1`。
   - `creo_execute_ir` 落盘 `jobs/<job_id>/analysis_context.json`，使 `creo_get_job` 四种详情视图（`full`/`compact`/`poll`/`summary`，含分页 `job_pages.py`）与 CLI 共用同一核对引擎。
2. **阶段 4B · 重建后的安全参数联动（`FEAT-257`）**：
   - `parameters[]` 改为标准 RFC 6901 数组索引 JSON Pointer（如 `/nodes/2/dimensions/0/value`，附 `node_id`、`source_feature_id`、`semantic` 与世界坐标 `locator`；旧式 `/nodes/<node_id>/...` 仅在唯一 ID 时兼容）。
   - 新增 `crosscad/param_edit.py`：按特征标签与几何定位消歧，区分半径/直径倍率；节点重排、歧义、重复/缺失绑定、派生/阻断参数或修订过期一律返回 `native_write_allowed=False`（零写入）。
3. **阶段 4C · 递归多级装配导出、断点续建与重开位姿核对（`FEAT-257` / `BUG-369`）**：
   - 修复 `assembly_export.py` 导出嵌套子装配时漏写 `source.path` 的实机缺陷；`build_creo_analysis_doc` 支持递归导出并按内容摘要去重（同名异件不合并），改写 `doc_key` 后移除冗余内联 `subassembly_graph`。
   - 新增 `crosscad/assembly_runner.py`（全树预检、`creo-asm-checkpoint/1` 断点续建、断线恢复轮询原 `job_id`、修订漂移阻断）与 `compose_world_instances` / `verify_reopened_assembly_instances`（支持 `allowed_model_names` 严格校验 Creo 装配拷贝名 `C_<parent_hex>_<idx>`，错位/错向/错引用均判失败）。
4. **2026-12-26 手动伸缩梯反馈、阶段 2 实机与通道稳定性增强（`BUG-369` / `FEAT-257`）**：
   - `bridge_parts/channel.py` 对 Windows `WinError 5/32/33` 增加归属校验的有界指数退避重试，消除极短间隔连跑锁竞争。
   - 新增 `creo_execute_ir(dry_run=true)`、`creo_new_sheetmetal(replace_if_exists=true)`、`creo_capabilities` `unavailable_exact_match`、钣金尾随实体切除/圆边倒角/`revolve` 共线轴自动闭合、`up_to_surface` 基准停止面自动标记并生成偏移基准面、以及 `audit_assembly_transforms_against_recipe` 装配旋转序与质心审计；同步更新 `creo-modeling` 手册与配方。
   - 离线 CLI 新增 `plan-assembly`（多级装配自底向上规划），`creo_execute_ir` 支持 `.analysis.json` 基准偏差顶层告警提升（`BASELINE_DEVIATION_EXCEEDED`）。

## 升级提示与未测范围

- **纯 Python / 文档变更，无需重编 `creo_worker.exe`**；直接更新源码并重启 MCP 服务即可生效。
- 完整验收记录与证据见 [RELEASE-0.119.0.md](../validation/RELEASE-0.119.0.md)；全量单测与 Creo 10 实机验收均已通过（以本版绑定的 `tools/test_unit.py` 报告与发布后回填为准）。
- 未测范围：车架重叠多环选区 `region_anchors`（C++）、`native/ir_source_export.cpp` 纯曲面 `quilts[]` 基准直出（当前可通过可选 `source_inspection` 补全）、异步 `creo_get_job` 回执直接携带 `mass_properties.inertia`、参数联动扩展（拉伸深度/圆角/阵列/显式约束）、挖掘机 5 零件及 79 实例 `exc_undercarriage_asm` 全量实机验收、独立机器 B 与 SolidWorks 消费端验证。本版全程零 SolidWorks 调用。
