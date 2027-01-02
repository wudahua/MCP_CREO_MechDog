# FEAT-299 模型设计意图理解（Design Intent）总体规划

类型：功能
优先级：P1
状态：规划中（未排期）
目标版本：未排期
来源与关联：[能力地图](../CAPABILITY_MATRIX.md) · [统一台账](../BACKLOG.md) · [架构](../development/ARCHITECTURE.md)

## 目标与范围

让 `MCP_CREO_MechDog` 从“按指令生成和修改静态几何”演进为“**理解每个零件与装配体的构造因果、参数驱动关系、功能语义与工程不变量，并在改模前后自动验证设计意图是否被破坏**”。

本规划基于仓库 `v0.154.1`（commit `6af0d563`）源码底座，吸收参数化 CAD 前沿范式（约束意图树、父子依赖与显式引用、语义特征级编辑、原生特征树操作），拆分为 **4 个独立可验收、可单独发版** 的阶段。

> [!NOTE]
> 本文档中的所有新模块名、虚拟 `section` 名、JSON 字段名与报告名均为**待实施规划设计**，当前 `v0.154.1` 尚未实现或注册。

---

## 现状盘点（`v0.154.1` 现成底座）

| 维度 | 已具备的现成能力 | 当前缺口 |
| --- | --- | --- |
| **特征父子拓扑** | `native/generic_inspection.cpp`（L409–L430）已调用 `ProFeatureParentsGet` / `ProFeatureChildrenGet` 并写入 `features[].parent_ids` / `child_ids` | 仅有原始平铺数组，未合成为 DAG、未算修改影响半径（Blast Radius）、未做逻辑功能分组 |
| **草图约束与尺寸** | `native/generic_inspection.cpp`（L319）已调用 `ProSectionConstraintsIdsGet`；`crosscad/sketch_map.py` 已有 `design_intent_metrics`；`results/model_summary.py` 已有 `dimensions` / `sketch_dimensions` / `parameters` | 尚未采集模型/特征级关系式（`ProRelsetRelationsGet`）与草图约束类型计数摘要（`ProSectionConstraintsGet`），无法精确区分“公式从动尺寸”与“独立主控尺寸” |
| **语义引用与持久化** | `semantic_ref`、`edge_filter`、`as_quilt` 持久别名、`model_registry.py`（`model.json` + sidecar 机制） | 缺少业务层的 **Intent Card**（语义角色标签 + 可执行工程不变量声明与自动复核） |
| **改参验证闭环** | `hole_edit_check.py`、`flange_evidence.py`、`blind_hole_check.py`、L4 改参核验、`model_transaction.py` 回滚 | 零散面向单类孔/法兰，尚未抽象为通用的“主参数扰动 ±δ → 校验不变量 → 自动回滚”健壮性沙箱 |
| **哑模型识别与装配** | `stl_recognition.py`、`stl_mixed_holes.py`、`stl_stepped_bores.py`、`stl_sections.py`；`native/assembly_constraints.cpp`、六自由度探针（`FEAT-267`）、配对间隙体检（`FEAT-282`） | 识别器目前只消费 STL 网格，未直接消费 B-Rep `surfaces`/`edges`；装配信息分散，缺统一的定位链 + 自由度 + 间隙意图图 |

---

## 总体四层架构

```mermaid
flowchart TB
    subgraph L4["L4 功能语义与验证层 (Phase 2A / 3 / 4)"]
        IC["Intent Card 伴生协议\n语义角色标签 + 工程不变量"]
        PG["参数扰动沙箱 (Perturbation Gate)\n微调 ±δ -> 再生校验 -> 自动回滚"]
        BR["B-Rep 意图反推\nSTEP / 历史哑模型特征与对称/同轴推断"]
    end

    subgraph L3["L3 设计意图图合成层 (Phase 1 / 2B / 4B)"]
        DG["Design Intent Graph (纯 Python 合成)\n父子 DAG / 影响半径 / 驱动参数分层 / 逻辑功能组 / 装配自由度链"]
    end

    subgraph L2["L2 原生只读快照与约束层 (已有 + Phase 2B 增量)"]
        INSP["saved_reloaded inspection 快照\nfeatures(parent_ids/child_ids) + dimensions + parameters\n+ [Phase 2B] relations + sketch_constraints_summary"]
        ASM["assembly_constraints + component_bounds\n+ 6-DoF 探针 + clearance 间隙"]
    end

    subgraph L1["L1 MCP 接口与预算守卫 (零 compact 工具膨胀)"]
        API["creo_inspect_model(section='design_intent')\n严格 <= 32 KiB 预算 · Fail-Closed 标注 inferred vs native_verified"]
    end

    INSP --> DG
    ASM --> DG
    IC --> DG
    DG --> API
    IC --> PG
    BR --> DG
```

### 三条硬护栏

1. **不膨胀 `compact` 工具面**：设计意图查询优先以 `creo_inspect_model` 的新虚拟只读 section `"design_intent"` 暴露，守住 `compact` 24 工具 / 40 KiB 硬上限，不随意新增顶层工具。
2. **原生事实与启发式推断严格隔离（Fail-Closed）**：Toolkit 直接回读数据标 `source="native_verified"`（如 `parent_ids`、关系式绑定、配合约束）；规则/几何推断数据标 `source="inferred"` + `confidence`（如“推断该阵列与主孔同轴”），严禁混淆。
3. **保存重载单向可信**：所有设计意图分析只消费 `saved_reloaded` / 修订绑定的快照（沿用 `hole_edit_check.py` 的 `revision` + `part_sha256` 强校验），不基于脏内存下结论。

---

## 分阶段实施路线（Phase 1 → Phase 4）

### Phase 1：只读设计意图图 MVP（纯 Python，零 C++ 重编）

- **目标**：AI 打开任何现有 `.prt` / `.asm` 后，**1 次调用**看清特征父子因果、修改影响半径、可改驱动尺寸分层、逻辑功能聚类与装配邻接关系。
- **规划改动**：
  - 新增 `src/creo_mechdog/design_intent.py`（纯 Python 合成引擎）：
    1. **Feature Dependency DAG**：解析 `features[].parent_ids` / `child_ids`，计算拓扑深度、`direct_children`、`transitive_descendant_count`（影响半径 / Blast Radius）、根基准（Root Datums）与叶特征（Leaf Features，如圆角/倒角）；内置环检测与缺失 ID 容错。
    2. **Parameter & Dimension Classification**：聚合 `dimensions`、`sketch_dimensions`、`parameters`，按所属特征归组，标记尺寸类型（线性/半径/直径/角度）与所属特征的影响半径。
    3. **Logical Feature Grouping（启发式聚类，`source="inferred"`）**：归并常见模式（`sketch + extrude` 配对、`leader + pattern` 阵列族、同轴圆柱面孔群、末尾成组 `round`/`chamfer`），压缩 AI 阅读 token。
    4. **Assembly Intent View（装配体）**：整合 `components`、`component_bounds`、`component_cylindrical_axes` 与已有装配约束记录，输出组件定位方式与接触邻接图。
  - 扩展 `src/creo_mechdog/results/model_summary.py` 与 `src/creo_mechdog/model_queries.py`：注册只读虚拟 section `"design_intent"`，支持 `detail="compact"`（严格 ≤ 32 KiB 预算裁剪）与 `detail="full"`（完整 DAG 边表）。
- **原生重编需求**：无需重编 `creo_worker.exe` 或常驻回调 DLL。

### Phase 2A：Intent Card 语义角色与工程不变量协议（纯 Python）

- **目标**：解决跨轮对话/换 Agent 后无法识别特征与尺寸语义职责、改模时无意破坏工程约束的痛点。
- **规划改动**：
  - 新增 `src/creo_mechdog/intent_card.py`，将 Intent Card 存放在受管 `model.json` 伴生索引中（不污染 `.prt` 内部数据）：
    - **Semantic Roles（语义角色）**：为关键特征/面/参数声明职责别名（如 `mounting_flange`、`m4_bolt_pattern`、`wall_thickness`）。
    - **Engineering Invariants（可执行工程不变量）**：支持声明并在每次 `final_reload` 后自动校验，输出 `intent_invariant_report`：
      - `single_material_solid`（保持单实体）
      - `coaxial`（目标特征/孔保持同轴）
      - `symmetric_about_plane`（质心/成对特征关于对称面保持对称）
      - `through_hole_clear`（复用 `check_through_hole_z` 验证通孔未被堵死）
      - `clearance_range`（装配指定组件对间隙保持在 `[min_mm, max_mm]`）
      - `seam_g1_max_deg`（曲面中缝 G1 夹角 `< threshold`）
- **原生重编需求**：无需重编 `creo_worker.exe` 或常驻回调 DLL。

### Phase 2B：关系式与草图约束原生采集（轻量 Native 只读）

- **目标**：将“关系式驱动链”与“草图约束完备度”升级为 `source="native_verified"` 原生实测事实。
- **规划改动**：
  - 在 `native/generic_inspection.cpp` 补充只读采集：
    - `ProRelsetRelationsGet`：提取模型/特征级关系式原文与解析出的左侧被驱动符号（`driven_symbols`），写入 `inspection.relations`；
    - `ProSectionConstraintsGet`：输出各草图约束类型计数（如 `tangent`、`symmetric`、`coincident`、`horizontal`、`equal_radius`）与是否刚体/欠约束摘要。
  - 在 `design_intent.py` 中自动消费上述数据，将尺寸精确分为：`formula_driven`（公式从动，勿硬改）、`independent_driving`（主控尺寸）、`under_constrained_risk`（欠约束高风险草图）。
- **原生重编需求**：须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。

### Phase 3：参数扰动健壮性沙箱（Perturbation Gate）

- **目标**：建立“真承载设计意图 vs 碰巧画对尺寸”的自动化体检标准。
- **规划改动**：
  - 新增 `src/creo_mechdog/intent_perturbation.py`，复用 `model_transaction` 回滚与 `hole_edit_check.py` 严格修订核验：
    1. 接收 1–N 个主控尺寸与扰动幅度（如 `±5%` 或显式试探值）；
    2. 在可回滚事务/临时副本中依次应用改参 → 再生；
    3. 自动校验：`failed_features == 0`、无新增 `disconnected_lump`、预期拓扑响应成立（非静默无操作）、Phase 2A 声明的全部工程不变量仍满足；
    4. 自动回滚复原原模型，输出 `intent_robustness_report`（逐参数标记 `PASS` / `BROKEN_CHILD_FEATURE` / `INVARIANT_VIOLATED` / `SILENT_NOOP`）。
- **原生重编需求**：纯 Python 编排（复用现有写参/再生/回滚链路）。

### Phase 4A / 4B：B-Rep 哑模型意图反推与装配功能自由度图

- **Phase 4A（纯 Python）**：新增 `src/creo_mechdog/brep_intent_infer.py`，将现有 MD06/MD07 识别算法（`stl_recognition.py` / `stl_mixed_holes.py` / `stl_stepped_bores.py`）下沉至 B-Rep `surfaces`/`edges`，从无历史 STEP / 导入件中反推通孔/盲孔/沉头/阶梯孔、同轴轴线族、等距/圆周孔阵、全局对称面与等壁厚薄壁对；全部标为 `source="inferred"` + `confidence` 并汇入 `"design_intent"` 视图。
- **Phase 4B（纯 Python）**：整合 `assembly_constraints.cpp` 已采集配合、六自由度探针（`FEAT-267`）与配对最小间隙（`FEAT-282`），在装配 `"design_intent"` 中输出基础固定件 → 逐级配合定位有向图、剩余自由度摘要（固定/旋转/滑动）及关键间隙联动预警。

---

## 阶段总览

| 阶段 | 核心产出 | 变更类型 | 状态 |
| --- | --- | --- | --- |
| **Phase 1** | `section="design_intent"`（父子 DAG + 影响半径 + 尺寸分层 + 聚类 + 装配邻接） | 纯 Python | ✅ 已完成（`codex/feat-299-phase1`，待合入） |
| **Phase 2A** | Intent Card 语义角色与可执行工程不变量自动校验 | 纯 Python | ✅ 已完成（`codex/feat-299-phase2a`，待合入） |
| **Phase 2B** | 原生关系式 `relations` + 草图约束类型摘要采集 | 轻量 Native 只读 + Python | ✅ 已完成（`codex/feat-299-phase2b`，待合入） |
| **Phase 3** | 参数扰动沙箱体检（`intent_robustness_report`） | Python 编排 | ✅ 已完成（`codex/feat-299-phase3`，待合入） |
| **Phase 4A/4B** | B-Rep 哑模型意图反推 + 装配自由度功能链 | 纯 Python | ✅ 已完成（`codex/feat-299-phase4`，待合入） |

---

## 实机验收证据

### Phase 1（Creo 10.0.0.0，分支 `codex/feat-299-phase1`）

- 报告：[feat299_phase1_live.json](../../build/feat299_phase1_live.json)（由 `tools/live_tests/test_feat299_phase1_live.py --live --confirm-session-usable` 生成）。
- 多孔法兰（`model_id=87be47eb387b4680981aee86e1590c19`，`job_id=4c69bf8ae39441f19e6932c984e8c34d`）：`compact_bytes=25302 <= 32768`，`dag_nodes=25`，`dag_edges=44`，`max_depth=5`，`has_cycle=false`，`total_dimensions=91`，逻辑聚类命中 `coaxial_hole_group` / `pattern_family` / `sketch_feature_pair`（均为 `source="inferred"`），最高影响半径特征 `RIGHT(16)` / `FRONT(16)` / `TOP(13)`。
- 2 件配合装配（`model_id=365f35ad449345348cce937eeb426749`，`job_id=027e9ce20eb940cd9829b66dd99353b1`；轴套 `bf548818702a42328b636b711e153d2b`）：`compact_bytes=7812 <= 32768`，组件 40（`fix`）/ 组件 43（`mate` + `insert`）均 `underconstrained=false`（`source="native_verified"`），AABB 邻接 `aabb_gap_mm=0.0`（`contact_or_overlap`，`source="inferred"`）。
- `compact` 工具总数维持 **24**，golden 快照零改动。

### Phase 2A（Creo 10.0.0.0，分支 `codex/feat-299-phase2a`）

- 报告：[feat299_phase2a_live.json](../../build/feat299_phase2a_live.json)（由 `tools/live_tests/test_feat299_phase2a_live.py --live --confirm-session-usable` 生成）。
- 法兰（`model_id=68fcec2d71f5461e81de2ed393620fca`）：附加 Intent Card 后 `.prt` SHA-256 逐字节未变（`a6be3fd201c72c52b4f9dddccec656ac625169b77b3385008b8775baec377d10`）。
- 合法 `final_reload` 改模（对称阶梯环，`job_id=89d57224efb54865b12efed3398f201b`）：自动校验 `intent_invariant_report.overall_status="passed"`。
- 破坏对称与同轴的 `final_reload` 改模（偏置凸耳，`job_id=03c0ab7a6ab74ebe9a0c867fcc9f9bf8`）：自动校验 `intent_invariant_report.overall_status="failed"`，精准命中 `coax_bore_rim`、`sym_yz`，并在作业回执与 `section="design_intent"` 中一致透出。

### Phase 2B（Creo 10.0.0.0，分支 `codex/feat-299-phase2b`）

- 执行器重编：`build/creo_worker.exe` SHA-256 = `57fa04e9eb5f2c60c98d9dfb17c0ced0b4a0563a6691f5b762133a3fe408d6e9`（未改动常驻回调 DLL）。
- 报告：[feat299_phase2b_live.json](../../build/feat299_phase2b_live.json)（由 `tools/live_tests/test_feat299_phase2b_live.py --live --confirm-session-usable` 生成）。
- 参数化平板（`model_id=9f998722ffb04d6eab01537bf3cd045a`，建件 `694a6033c4564a3fa028402e179602e1`，关系式 `aa71f0e91f3743d7ab71e6b444c16ffe`）：原生回读 `model_lines=["d20 = BASE_THICK * 1.0"]`、`driven_symbols=["d20"]`；尺寸分层精确区分 `formula_driven=1` / `independent_driving=20`（`source="native_verified"`）。
- 草图约束摘要：`SK_PLATE(40)` 与 `PLATE_BODY(49)` 均原生回读 `total_constraints=10`、`enabled_count=10`、`denied_count=0`、`dimension_count=8`、`entity_count=9`、`by_type={COLLINEAR_LINES:2, HORIZONTAL_ENT:2, SAME_POINT:4, VERTICAL_ENT:2}`（`under_constrained_risk=false`，规则标记 `source="inferred"`）。

### Phase 3（Creo 10.0.0.0，分支 `codex/feat-299-phase3`）

- 报告：[feat299_phase3_live.json](../../build/feat299_phase3_live.json)（由 `tools/live_tests/test_feat299_phase3_live.py --live --confirm-session-usable` 生成）。
- 沙箱隔离策略：优先经 `model_replay.extract_model_replay_plan` 在唯一临时模型名上重放并施加 `set_dimensions`，规避 Creo 同名会话来源冲突；不可重放模型回退克隆目录；`finally` 强制清理并核对源模型 `revision` 与磁盘 `.prt` SHA-256。
- 正例（`model_id=6c810e770d4f48a09dfec25bb6b1223f`，通孔深度 `20 mm`）：扰动 `d20` ±5%（`9.5` / `10.5`，作业 `ebfa6ef7...` / `13dff6bf...`）→ `overall_status="PASS"`，3/3 不变量通过，`rollback_verified=true`，`sandbox_models_cleaned=2`。
- 反例（`model_id=5896697e6a274d27a59cdc737e007fb7`，有限切深 `10 mm`）：扰动 `d20` → `14.0`（作业 `94d03042...`）→ `overall_status="INVARIANT_VIOLATED"`（精准捕获 `bore_clear`：`observed_z_mm=[0.0, 10.0]` vs `expected=[0.0, 14.0]`），`rollback_verified=true`，`sandbox_models_cleaned=1`。

### Phase 4A/4B（Creo 10.0.0.0，分支 `codex/feat-299-phase4`）

- 报告：[feat299_phase4_live.json](../../build/feat299_phase4_live.json)（由 `tools/live_tests/test_feat299_phase4_live.py --live --confirm-session-usable` 生成）。
- Phase 4A（STEP 往返无特征导入件）：源法兰 `92d081ad0da444e1b3051e3cf59d21f4`（`246865f9...`）导出 STEP 后经 `import_geometry` 重新导入为哑 B-Rep `4b97ab215f594ff3b1a64133bf7fff00`（`f48835cc...`）；`is_featureless_import=true`、`inferred_hole_count=5`、`coaxial_family_count=5`、精确反推 `circular_pattern`（4×Ø8.0，PCD 60.0，90°，置信度 `0.9`）与三个对称面 `YZ(0)` / `XZ(0)` / `XY(6)`（`match_ratio=1.0`，置信度 `0.95`），全部标记 `source="inferred"`。
- Phase 4B（装配自由度与间隙预警）：装配 `f010f5d1fcf94122b9f7ee2012572aa4`（`f76e50ec...`），`base_fixed_feature_ids=[40]`、有向定位边 `feature:40 -> C_F76E50EC99A8477C_1`（`mate` + `insert`），剩余自由度分类 `40: fixed (0 DoF)` / `43: revolute (1 DoF)`（均标 `source="inferred"`、`basis="recorded_constraint_types_no_6dof_probe"`），AABB 代理预警明确标注 `basis="aabb_proxy_not_exact_clearance"`。

---

## 统一验收口径

1. **离线单测门禁**：每阶段补充 `tests/unit/test_design_intent_*.py`，覆盖 DAG 环检测与影响半径计算、不变量正/反例、32 KiB `compact` 预算裁剪、`inferred` 与 `native_verified` 隔离、`saved_reloaded` 强校验；运行 `tools/dev_check.py` 与全量单测绿通。
2. **Creo 10 实机闭环**：
   - **Phase 1 / 2A**：选取多孔法兰与多件装配体各 1 例，核对 `"design_intent"` 输出与 Creo 模型树、配合及不变量 100% 一致；
   - **Phase 2B**：在含 `set_relations` 与草图约束的真实零件上核对 `relations` 与约束计数回读；
   - **Phase 3**：正例（全约束联动件）+ 反例（欠约束/改参必撞件）各 1 例，验证沙箱精准区分且回滚后原模型零残留；
   - **Phase 4**：导入无参 STEP 零件，验证孔系/同轴/对称推断及 `source="inferred"` 标注准确。

---

## 新环境开工检查清单

1. 拉取最新 `main`，确认存在本卡且工作区干净。
2. 确认 Python 3.12 开发环境已安装 `requirements-dev.txt`（含 `crosscad-ir`、`ruff`、`clang-format` 与 editable 指向当前主检出）。
3. 从 `main` 切出阶段短分支（例如 `codex/feat-299-phase1-design-intent`）启动 **Phase 1**：
   - 先读 `src/creo_mechdog/results/model_summary.py`、`src/creo_mechdog/model_queries.py` 与 `native/generic_inspection.cpp`（L310–L440）核对真实字段结构；
   - 保持 `compact` 工具总数不变，遵守 32 KiB 预算与 Fail-Closed 口径。
4. 按 `docs/DEVELOPMENT.md` 与 `docs/development/RELEASING.md` 完成单测、实机验收与阶段发版。
