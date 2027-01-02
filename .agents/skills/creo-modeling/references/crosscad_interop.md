# CrossCAD-IR 与 Creo 特征互转

[CrossCAD-IR](https://github.com/wudahua/CrossCAD-IR) 是跨 CAD 规范唯一事实源。调用基线 **0.160.0**（锁定 `crosscad-ir @ v1.5.0`，支持 `crosscad-ir/1.5`～`1.0` 与 `0.8.0-mechdog-draft`）。先查 `creo_server_info.crosscad`，`conformance_level="L2"` 描述服务离线能力，L3 证据只覆盖实际运行的夹具。

- `crosscad-ir/1.2` 必填 `extrude_direction_basis`，缺失报 `MISSING_EXTRUDE_DIRECTION_BASIS`。新图优先 `sketch_frame`，方向跟随草图。`1.0` / `1.1` 的 `source_cad="catia"` 与 Creo 在省略该字段时采用草图方向。显式 `canonical_datum` 沿用旧基准方向规则。
- `face_index`、`edge_indices`、`edge_conditions`、`select_all_edges` 均触发 `TOPOLOGY_INDEX_IN_EXCHANGE`。用几何条件定位面或边。
- 私有字段按命名空间声明。未声明报 `EXTENSION_UNDECLARED`。只列入 `extensions_used` 的异构扩展会被忽略，检查 `EXTENSION_IGNORED:<ns>` 和 `paths`。几何必需项放入 `extensions_required`，无法执行时报 `EXTENSION_REQUIRED_UNSUPPORTED`，`native_called=false`。
- 在规范仓运行 `crosscad-ir conformance run --level L2 --cad creo --adapter "python -m creo_mechdog.crosscad conformance-adapter"`，L1 同理。解释器需已安装本项目。
- 在 Creo 仓运行 `python tools/crosscad_evidence.py --run-live --repo-root ../CrossCAD-IR --output-dir ../CrossCAD-IR/evidence/creo --cad-version "Creo 10.0.0.0" --operator <操作者> conformance/valid/core/dual_verified_plate.json`。先核对实机版本，串行执行，busy 即停。已有终态可改用 `--receipt job.json --mass-properties mass.json --inspection inspection.json`。七个内置夹具按 LF 摘要匹配解析基线，其他夹具传 `--baseline baseline.json`（SI）。须有 `final_reload` 及布尔重载成功标志。最后在规范仓运行 `crosscad-ir evidence verify evidence/creo`。

> 0.129.0（FEAT-263）锁定 CrossCAD-IR v1.3.0，增加 `crosscad-ir/1.3` 消费（C1 36/39）。`draft` 仅支持无偏移基准面、轴向拔模和平面锚点。`rib` 仅支持单直线，外置折边限 90° 外尖角总高，开放偏移限 XY 矩形独立平面，无关联偏移历史。1.3 拉伸用 `end`，禁用 `end_condition`。旋转曲面必须显式给出二维 `axis`。

> 适用边界：本文讲**跨软件特征图互转**（MechDog Exchange Profile `1.3.0`，`schema_version` 支持 `"crosscad-ir/1.3"`、 `"crosscad-ir/1.2"`、`"crosscad-ir/1.1"`、`"crosscad-ir/1.0"` 或 `"0.8.0-mechdog-draft"`，并自 **0.117.0** `FEAT-257` 起支持单文件分析信封 `"creo-analysis/1"` 直读隔离与 `export-analysis`/`inspect-analysis`/`preflight` CLI，同时禁用同目录伴生文件探测；`.analysis.json` 信封另兼容 `"0.8.0-draft"` 自动归一化与 `ir.graph`/`out2_recipe.graph` 解包）如何通过 `creo_execute_ir`、离线 CLI 与装配管线落到 Creo。历史基线 **0.122.0**（`FEAT-259` 升级 Profile `1.2.0`［38 词表；0.126.0 起 C1 **35/38**］：解除 `BUG-115` 同图 `trim_surface` 末尾限制支持级联 `trim_surface → trim_surface → knit_surface → solidify/thicken`，新增 `surface_cut`（→`solidify(mode="cut")`）与 `var_fillet`（→`round(variable_radii=...)`），`surface_extrude` 支持 `draft_angle`；并交付原生 `surface_extend`、`delete_body`、`delete_quilt` 及 `surface_boundary_fill` Creo 10 探针边界固化；此前 **0.121.0** 含 `FEAT-257` 阶段 4B 扩展与 `FEAT-258` 全量 56/56 黑盒回归 `run_id=e21456`；此前 **0.120.1** 含 `BUG-371`/`BUG-372`；此前 **0.120.0** 闭环 `BUG-369`；此前 **0.119.0**–**0.112.0** 见台账档案）；调用前先用 `creo_server_info` 核对服务版本。

## 1. 入口：`creo_execute_ir` 与格式政策

`creo_execute_ir` 按 `schema_version` 分流：

- **正式版支持：`crosscad-ir/1.3`、`crosscad-ir/1.2`、`crosscad-ir/1.1`、`crosscad-ir/1.0` 或 `0.8.0-mechdog-draft`（均要求 `units="meters"`，MechDog Exchange Profile）**
  - 由 `src/creo_mechdog/crosscad/` 在**提交任务前离线编译**为 Creo 原生 operations，再走标准 job 执行。C4 导出 `normalize_creo_ir_source` 默认输出 `crosscad-ir/1.0`（可传 `schema_version="0.8.0-mechdog-draft"` 回退）。
  - **失败关闭（Fail-Closed）**：任何结构错误或任一节点 GAP → 整张图离线拒收（`CROSSCAD_PROFILE_INVALID` 或 `CROSSCAD_GAP_REJECTED`），**零 Creo 调用（`native_called=false`）、不建半成品、不改模型、不写盘**；回执一次给全 `errors[]`、`gaps[]`（含 `node_id`/`reason_code` 或 `code`/`hint`）与逐节点 `compatibility[]`。
- **已退场：`creo-ir/1.0`（`0.112.0` `FEAT-236` 移除）**
  - 传入 `schema_version="creo-ir/1.0"` 会被离线拒收并返回 **`IR_SCHEMA_VERSION_REMOVED`**（`native_called=false`），不再执行 legacy `ir_compiler.py` 路由。请统一迁移至 `crosscad-ir/1.1`/`1.0`/`0.8.0-mechdog-draft`（见 §9 对照表）。
- 其他或缺失 `schema_version`：离线拒收（`IR_INVALID_SCHEMA_VERSION` / `UNSUPPORTED_SCHEMA_VERSION`），零 Creo 调用。

### 1.1 参数硬规则

1. `ir` 与 `ir_file` **严格二选一**（同时传或都不传立即返回 `IR_INVALID_INPUT`，零 Creo 调用）。
2. 大载荷优先 `ir_file`：必须是**绝对路径**，支持裸 graph JSON、SW `.analysis.json`（优先从 `ir.graph` 提取，兼容 `out2_recipe.graph` / 旧信封）、`creo-analysis/1` 单文件分析信封，或 `crosscad-package/1` 的 `parts/<key>.ir.json`（自动定位同目录 `<key>.baseline.json`，回执 `ir_file` 记录给出 `baseline_path`/`baseline_sha256` 与包内 `package_schema`；文件上限 16 MiB）。**前置必查**：先对照 `ir.graph._note`、`_reverse_notes`、`ir.verification.mechdog_report` 与 `.analysis.json` 的 `recipe.features` / `recipe.mass_properties`；凡标有 `com_supplement` / “可表达子集” / 缺特征（如 `helix`/`hem`/孔）时，**禁止**仅凭 `saved_file_reloaded_and_verified=true` 交付残件，须补建缺失特征并做 V/A/CG/bbox 全量对账。支持只读 **`creo_execute_ir(..., dry_run=true)`**（离线编译+预检，`native_called=false`）及 CLI `python -m creo_mechdog.crosscad compile` / `preflight` / `verify`。
3. `model_id` / `expected_revision` / `model_name`：新建零件可用 `model_name`（**0.113.0 `FEAT-245`**，与 `model_id` 互斥）显式指定规范模型名；改已有模型必须带最新 `expected_revision`。
4. `verify_mode` 三档（`creo_execute_ir` 默认 `final_reload`）：
   - **`final_reload`（默认，交付与验收唯一推荐）**：执行后保存并重载核验，只有看到 `saved_file_reloaded_and_verified=true` 才能宣称验收通过；SW/Creo 几何对比（Mode B / `compare_against_baseline`）非 `native_executed` 且 `saved_reloaded` 时判 `NOT_SAVED_RELOADED` 失败。
   - **`memory`（快速迭代 / GAP 小样探路）**：仅在内存中建模检查，省去重载开销；适合验证编译后特征能否在目标内核再生。**禁止**拿 `memory` 通过冒充最终交付验收。
   - **`every_step_reload`（逐步重载排障，昂贵）**：仅用于定位是哪一步导致再生崩溃/漂移，不用于正常批量生产。

### 1.2 `*.ir_skeleton.json` 非可执行特征骨架快速识别与止损规则

部分源端工具会导出仅含特征清单而不含草图几何的骨架文件（常见命名为 `*.ir_skeleton.json`）：

1. **特征指纹**：顶层缺失 `units="meters"`；多数 `nodes[]` 元素包含 `ir_category` + 嵌套 `params`，但缺失扁平 `type` 与 2D/3D 草图坐标架（`frame`）及曲线图元定义。
2. **离线预检与紧凑回执（`0.120.1` `BUG-371`）**：调用 `creo_execute_ir(ir_file=..., dry_run=true, response_detail="compact")`（或 `"summary"`/`"poll"`）不会吐出几百条原始错误导致截断，而是返回 **< 8 KB** 的聚合回执：含 `error_summary`（按错误码计数）、`total_error_count`、`errors` 前 20 条样例 + `truncated_error_count`、`suspected_skeleton_ir: true`、`skeleton_ir_stats` 与明确 `hint`（`response_detail="full"` 仍保留完整明细）。
3. **止损铁律**：一旦识别为骨架文件，**立即停止建模尝试**，严禁凭空捏造草图几何、严禁导入实体冒充特征互转；保留现场并要求源端补全草图几何、坐标架与扁平节点类型后，输出标准 `crosscad-ir/1.0` 或 `crosscad-ir/1.1`（`units="meters"`）再提交。

### 1.3 IR Layer 1 规范字段 vs Creo 原生计划字段速查（0.160.0 / `BUG-424`）

切勿把 Creo 原生 `creo_execute_plan` 字段直接塞进 Layer 1 IR 节点（会触发 `UNDECLARED_VENDOR_FIELD` 离线拒收）：

| 语义 | CrossCAD-IR Layer 1 规范字段 | Creo 原生 `creo_execute_plan` 字段 | 备注 |
| --- | --- | --- | --- |
| 圆角相切传播 | `fillet.propagate_tangent`（bool） | `round.propagate`（`"single"\|"chain"`） | 单边圆角写 `propagate_tangent: false`；`0.153.1`（`BUG-422`）起 C1 默认启用 `prefilter_g1: true` 自动过滤光滑接缝与同链重复边 |
| 薄壁拉伸方向 | `extrude.thin=true` + `thin_type`（`"one_direction"\|"opposite_direction"\|"mid_plane"\|"two_direction"`）+ `thin_thickness`（m） | `extrude.thin_side`（`"side_one"` 等） | `two_direction` 仅 `crosscad-ir/1.5` 支持 |
| 切除入料方向 | `extrude.reversed`（bool）+ `extrude_direction_basis` | `extrude.into_material=true` / `direction` | Layer 1 无 `into_material`；若 SW 翻转帧引发 `CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED`，可在 `creo_execute_ir` 传 `datum_frame_policy="as_given"` 保留原 `reversed` |
| 拔模方向 | `extrude.draft_angle`（rad）+ **必填布尔 `draft_outward`** | `extrude.draft_angle`（deg，正负号编码方向） | `draft_angle > 0` 时不可误删 `draft_outward` |
| 反转切除侧 | `extrude.flip_side_to_cut=true`（仅 `crosscad-ir/1.5` 标定） | `extrude.cut_side="outside"` | `<1.5` 版本报 `GAP_UNSUPPORTED_SUBMODE`，切勿静默剥离该字段（会反向切除），请改走原生 `extrude` 或升至 `crosscad-ir/1.5` |
| 几何阵列标志 | 无（属供应商元数据，放 `extensions.<ns>`） | 无原生开关（Fail-Closed） | 若不影响几何可省略 |

### 1.4 0.160.0 曲线阵列、扭转弹簧与圆角容错增补

- **C1 `curve_pattern`（`FEAT-305` + `FEAT-303`）**：现已支持单元素 `features: ["n4"]`、开放或闭合 2D `line`+`arc`+`arc_3point` 连续轮廓链（例如皮带环）、继承种子草图平面偏移及常规闭合平面种子轮廓（与路径平面平行）；`offset_curve=true`、多特征/多体或非平行立齿（如径向履带齿）仍离线 fail-closed 并引导至原生 `creo_execute_plan(op="curve_array_extrude", plane_mode="planar"|"radial", ...)`。
- **扭转扫描/弹簧（`twist_rad`）**：Creo TOOLKIT 无通用扭转扫描（`twist_ctrl`/`twist_angle`/`twist_turns` 报 GAP）；弹簧/螺旋类请使用 `helix` 节点 + `sweep(path=helix_id)`（IR）或原生 `creo_execute_plan(op="helical_sweep", radius=..., pitch=..., turns=...)`。
- **圆角 `skip_failed` 与 `prefilter_g1`（`BUG-422` / `BUG-423`）**：`0.153.1` 起导入圆角默认 `prefilter_g1: true`；`0.160.0` 起 `on_reference_failure="skip_failed"` 同时兜底 `geometry_selector` 解析失败/歧义，并在回执 `degraded=true`、`skipped_reference_count` 与 `failed_references[]`（`reason="reference_resolution_failed"`）中如实披露（若全部引用均解析失败则仍失败关闭）。

## 1.5 `crosscad-package/1` 交换包与 `thicken` 厚度契约（先读，避免盲走 IR 直通）

SW 侧导出的 `crosscad-package/1` 目录通常包含：
- `manifest.json`：`conformance_level`（上游规范一致性标称，如 `"L2"`）、可选的 `creo_ir_direct_supported` / `recommended_route`；
- `README_REBUILD.md`：重建说明文字（**厚度口径可能与 IR/原生混写，见下方警示**）；
- `parts/<key>.ir.json`：`crosscad-ir/1.x` Layer 1 特征图；
- `parts/<key>.stages.json`：`mechdog-native-stages/1` **原生 `creo_execute_plan` 阶段配方**（已验证的精确原生操作序列）。

### A. `crosscad_ir.validate()` L1 通过 ≠ `creo_execute_ir` C1 直通
1. `crosscad_ir.validate()` 只检查 Layer 1 字段/引用/单位契约；C1 编译器是 38 种零件词表节点里的 35 种加上各节点内的受控子集。即使 `manifest.json` 标 `"conformance_level": "L2"`，也不代表 `creo_execute_ir` 能直接吃完整 `.ir.json`。
2. 正确顺序：先看 `manifest.json` 的 `creo_ir_direct_supported`/`recommended_route`；未给出时用 `creo_execute_ir(ir_file=..., dry_run=true)` 离线预演（`native_called=false`，零 Creo 调用）。
3. 若 `dry_run` 撞 `CROSSCAD_GAP_REJECTED`：
   - **区分两类 GAP**：① **数据/格式缺陷**（改错字段、坏引用、非法 NURBS 长度、闭合轮廓不自交失败等）→ 核对并修正真实数据错误、如实反馈上游；② **C1 子集/能力边界 GAP**（L1 合法但 C1 子集未覆盖）→ **严禁改动轮廓、坐标、曲线拟合或拓扑去硬凑 C1 子集**。
   - 紧凑回执（`response_detail="compact"` 默认）默认保留 ≤8 条 GAP 的完整 `message` 与 `node_id`（超限时先精简超长 `hint` 而不是删掉整条 GAP message），并在 `compatibility[]` 的 gap 项中带 `message`（修 BUG-385 前旧版曾因 compatibility 大 hint 挤占字节预算把 4 条 GAP 截成 2 条且 compatibility 缺 message）。若 `ir_file` 同目录有 `*.stages.json` 或上层/同层有 `crosscad-package/1` 的 `manifest.json`，回执还会直接给出 `native_stages_file` / `manifest_recommended_route` / `package_route_hint`。
4. 有 `<key>.stages.json` 时，**优先按原生阶段配方重建**（不经 C1 降级，几何与已验证配方一致）：
   - `stages.json` 顶层是 `mechdog-native-stages/1` 字典（`{"schema": ..., "stages": [{"stage_id": ..., "operations": [...]}, ...]}`），**不是** `plan_file` 能直接吃的裸数组（`plan_file` 遇 dict 报 `PLAN_FILE_NOT_ARRAY`）。
   - **推荐直接内联传 `operations`**：依次取每个 stage 的 `stage["operations"]` 列表，严格串行调用 `creo_execute_plan(operations=stage["operations"], model_name="<key>"（首段）/ model_id="<前段 model_id>" + expected_revision=<最新 revision>（后续段）, verify_mode="final_reload")`；未完成的 job 用 `creo_get_job(detail="poll", wait_seconds=60)` 轮询到终态再交下一段（Toolkit 单通道严禁并发提交）。
   - 若必须用 `plan_file`：把每个 stage 的 `stage["operations"]` 提取成纯 `[...]` 数组写到**包外临时目录**，再传 `plan_file`；**绝不修改原始交换包内的任何文件**。

### B. `thicken.thickness` 单侧/总壁厚公式与 `README_REBUILD.md` 警示
- **IR 层**：`thicken.thickness` 单位是米，语义取决于 `side`：
  - `side="both"`（对称加厚）：`thickness` 是**单侧厚度 T**（从中面两侧各伸出 T），**总壁厚 = `2 × T`**。C1 编译器自动换算为原生 `side="symmetric"`、`thickness = m_to_mm(T) * 2.0`。
  - `side="side1"` / `side="side2"`（单侧加厚）：`thickness` 即单侧厚度 T，C1 编译为原生 `positive` / `negative`、`thickness = m_to_mm(T)`。
- **原生 `creo_execute_plan` 层**：`thicken.thickness` 单位是 mm，`side="symmetric"` 时是**总壁厚**（两侧合计），`side="positive"` / `"negative"` 时是单侧壁厚。
- **换算公式（以此为准，不要靠猜文档措辞）**：
  ```text
  native_thicken_mm = ir_thickness_m * 1000.0 * (2.0 if side == "both" else 1.0)
  ```
  例：镜片 IR `thickness=0.001`（1.0 mm）`side="both"`：IR 单侧 1.0 mm、总壁厚 2.0 mm，原生 `thicken` 应传 `thickness=2.0, side="symmetric"`。
- **`README_REBUILD.md` 误导警示**：若说明文档统一写“`thicken` 的 `thickness` 为总壁厚”，但示例数字直接抄了 IR 单侧值 `0.001`（m）或换算成 `1.0` mm，则这里的 `1.0` 实际是 IR 单侧值而非原生总壁厚（镜框 IR `0.0022` → 原生 `4.4` mm 而文字可能写 `2.2` 或 `4.4`）。遇到文字与数值冲突时，**一律以 `parts/<key>.stages.json` 里原生 `thicken` 的实际 `thickness` 数值（mm）或上方公式为准**。（`README_REBUILD.md` 模板本体由上游 SW 导出包生成器产生，上游模板修正已记入台账跟踪。）

## 2. Profile 核心几何与单位规则（背熟这几条少踩坑）

- **单位**：图内长度一律**米（m）**，编译到 Creo 边界统一 ×1000 转毫米；角度除 `circular_pattern.angle_deg` 为**度 `(0,360]`** 外，其余（`revolve.angle`、`extrude.draft_angle`、`chamfer.angle`、`mate` angle `value`、`move_copy_body.rotate` 等）一律为**弧度（rad）**。
- **节点与 ID**：零件词表 34 种 + 装配词表 2 种（`component`、`mate`）共 36 种（旧版仍限 32 种），同一图严禁零件/装配词表混用（`MIXED_VOCABULARY`）；节点 `id` 匹配 `^[a-z][a-z0-9_]{0,27}$` 且唯一，严禁静默改名；所有引用只能指向**更靠前行号**的节点（`FORWARD_OR_UNKNOWN_REF`）。
- **草图 `frame` 必填且为唯一权威（D4）**：`sketch.frame = {"origin":[ox,oy,oz], "xdir":[...], "ydir":[...]}`（米制原点 + 单位正交向量，范数/正交误差 `<=1e-6`），法向由 `xdir × ydir` 右手派生。`ref.datum`（`front`/`top`/`right`）只作提示，不一致以 `frame` 为准（映射到 Creo 解析平面 `plane.origin/u_axis/v_axis`）。对于 SolidWorks `0.26.6` 等只写 `ref.datum`/`ref.offset` 而省略 `frame` 的导出件，默认仍严格拒收 `MISSING_SKETCH_FRAME`；**0.116.0（`FEAT-254`）起**可显式传 `infer_missing_datum_frames=true`，仅对无面锚点的标准 `front`/`top`/`right` 基准草图按确定性 Y-up 公式补齐并逐条发出 `CROSSCAD_SKETCH_FRAME_INFERRED` 告警（提升至顶层 `warnings`）。
- **活跃草图紧邻消费**：`extrude`、`revolve`、`rib` 等消费当前草图的节点，其 `sketch` 必须是紧邻的前一个节点（`SKETCH_NOT_PRECEDING`）。
- **禁假锚点与未解析锚点**：`near` 模长 `<=1e-12 m`（即 `[0,0,0]`）且未显式标 `"origin_anchor_verified": true` → `FAKE_ZERO_ANCHOR` 拒收（回转对称零件上经核实确实以原点为面中心的平面锚点，须显式加 `"origin_anchor_verified": true`）；`anchor_unresolved: true` → `ANCHOR_UNRESOLVED` GAP。推荐锚点字段为 `near`（米制 3D 点）、`kind`（`plane`/`cylinder`/`cone`/`line`/`circle` 等）、`dir`（单位法向/轴向）、`radius`（米）、`length`（米）、`adjacent_normals`。
- **SW 与 Creo `extrude.reversed` 法向约定（关键避坑，`FEAT-247` / `BUG-363` / `BUG-367`）**：SolidWorks IR 中零偏移标准基准面（`offset=0`，如 `motor.n3`/`n4`）的 `extrude.reversed` **相对于标称 `ref.datum` 正法向**（`front`=+Z、`top`=+Y、`right`=+X），翻转对齐时输出 `CROSSCAD_FLIPPED_FRAME_REVERSED_ALIGNED`；**0.116.0（`BUG-367`）起**对 SW 外偏移面翻转帧（`offset != 0` 且 `offset * dot(frame_normal, datum_normal) > 0`，如 `motor.n5`/`n6`：`datum="front"`, `offset=-0.01`, `frame.normal=-Z`）保留 `reversed` 原意并输出 `CROSSCAD_OFFSET_FACE_FLIPPED_FRAME_KEPT` 告警（不再静默丢料）；而 Creo 导出 IR 的 `reversed` 已相对 `frame.xdir × frame.ydir`。自 **0.115.0（`BUG-363`）** 起，`export_ir_source` 显式输出 `"source_cad": "creo"` 与 `"extrude_direction_basis": "sketch_frame"`，仅在非 Creo 来源时执行 `FEAT-247` 翻转对齐；自 **0.116.0（`BUG-367`）** 起所有编译期告警均同步提升合并到顶层 `result["warnings"]`（保留 `ir_compilation.preflight_warnings`）。
- **双侧拉伸导出与 `both_sides` 别名（`BUG-364`）**：0.115.0 起 `export_ir_source` 完整导出双侧 `through_all_both`、非对称双侧盲深 `depth2` 及单侧 `through_all` 的 `reversed`；C1 同时支持 `end="through_all"` + `both_sides=true` 等价映射为对称贯穿切。
- **圆角 `propagate_tangent` 与多边合批（`BUG-365`）**：0.115.0 起 `export_ir_source` 根据真实 `instr_types`（`101` 单边 vs `102`/`114` 切向链）导出 `propagate_tangent`，并将同一 `PRO_FEAT_ROUND` 内同半径同传播模式的 set 合批为单个 `fillet` 节点；C1 对 `propagate_tangent=false` 显式下传 `propagate="single"`。若使用旧版导出包（大量拆散单边且硬编码 `propagate_tangent=true`），可按同半径合并为 `round(reference_mode="single_feature", propagate="single")`（大幅提速并规避 G1 圆角转角吞边）。
- **装配变换（D5）**：`component.transform` 为 13 元组 `[r00..r22, tx, ty, tz, scale]`（`rotation_order` 默认 `row_major`，`P_parent = R·P_local + T`，平移米制，`scale>0` 常规为 1）。**高危提醒**：部分 SW 导出脚本（如 `gen_asm.py`）会把前 9 项按**列主序**展开（`R[i][j]=t[3*j+i]`），务必先查 `graph._reverse_notes.transform_convention` 并用 1 个非对称件锚点验算 `row` vs `column`！直接使用 `compile_assembly_fixed` 或 `plan-assembly`（会展开为无歧义 3×3 `rotation_matrix` + `rotation_convention="column"`）；若手工传 `transform_13`，记住 `transform_13[0:9]` 按行主序读取，列主序 13 元组须传 `rotation_convention="row"` 或转置后传 `rotation_matrix`。`R` 正交误差 `<=1e-5` 且 `det(R)≈+1`（`1e-5`）；遇到 `det≈-1`（`CHIRAL_MIRROR_TRANSFORM`）必须新建镜像零件 `.prt`，严禁改符号凑 `+1`。
- **图元细节**：`rectangle` 为中心+宽高（`cx,cy,width,height`）；`circle` 用 `diameter`（米）；圆弧首选 `arc_3point`（`x1,y1,xm,ym,x2,y2`），`arc` 的 `dir` 只能 `1`(CCW)/`-1`(CW)；`slot`/`slot_arc` 无原生槽口原语时展开为 2 线+2 半圆弧（微缝焊接上限 `0.01 mm = 1e-5 m`）；样条优先 NURBS 三元组 `control_points + knots + degree`（`BUG-380` 起只要给出 `control_points`+`knots` 即使省略 `degree`/`order` 也会按 `len(knots)-n_ctrl-1` 推断并优先走精确 NURBS，发出 `NURBS_KNOTS_PREFERRED_OVER_POINTS` 告警，绝不因同时带 `points[]`（扁平偶数长度列表）而静默忽略 `knots` 改走 `points` 插值；长度不满足 `len(knots)=n_ctrl+degree+1` 报 `GAP_INVALID_NURBS_KNOTS`。L1 前提不变：省略 `degree`/`order` 时必须同时给 `points` 才过 L1，仅给 `control_points`+`knots` 时须显式补 `degree`/`order`）；周期闭合样条用显式 `periodic:true`（`FEAT-240`）。

## 3. GAP 修复闭环（≤3 轮，写新修订文件）

1. **先离线预检，不碰 Creo**：在干净输出目录跑 `python -m creo_mechdog.crosscad compile <graph.json> --out <plan.json> --report <gaps.json>`。退出码 `0` 表示已生成 plan 数组且 `native_called=false`；退出码 `1` 只写 report、不写 plan。
2. **按诊断逐类修图，不猜参数**：
   - `CROSSCAD_GAP_REJECTED`：看 `gaps[].node_id` / `reason_code` / `hint` 与 `compatibility[]` 哪个节点非 `compiled`。
   - 非 C1 自动编译节点（见 §5）或满足不了 C1 前置条件的子模式（`CROSSCAD_GAP_REJECTED` 中的 **C1 子集/能力边界 GAP**，区别于字段/引用/几何格式写错的**数据缺陷 GAP**）：**严禁篡改轮廓、坐标、曲线拟合或拓扑去凑 C1 子集**。若来自 `crosscad-package/1` 包且带 `parts/<key>.stages.json`（或回执带 `native_stages_file` / `package_route_hint`），**优先按 §1.5-A 逐段串行执行 `.stages.json` 中的原生 `operations` 配方**；若只有裸 `.ir.json` 则改用 `creo_execute_plan` 原生 op（如 `sweep`/`loft`/`surface_trim`/`draft`）按节点语义重建。
   - `FAKE_ZERO_ANCHOR` / `ANCHOR_UNRESOLVED`：回到源端重新采样非原点锚点；仍失败则由 AI 用 `creo_inspect_model` / SW 分析接口测出真实面轴/法向后写入显式 `near`/`dir`，绝不把原点硬填成假坐标。
   - `CHIRAL_MIRROR_TRANSFORM`：先生成镜像零件 `.prt` 再装配，不改矩阵符号。
   - `anchor_degraded` / 近似节点：若 `approximated: true` 或存在 `omitted_features`，几何验收结论最高只能封顶 `approximated_geometry`（走 `APPROX_TOLERANCES` 档），不得宣称严格拓扑等价。
3. **补丁写新文件、有界重提**：每轮把修补后的 graph 写入**新的修订文件名/目录**（绝不覆盖源 graph 或源包），重新离线 CLI 编译通过后再调 `creo_execute_ir(ir_file=..., verify_mode="final_reload")`。
4. **轮次上限**：同一 GAP 修复预算 **≤3 轮**（其中同一假设失败 2 次必须先换策略）；超过 3 轮仍有未闭合 GAP，停止自动重试，列出剩余 GAP 并切换到 `creo_execute_plan` 手工分步建模。

## 4. 单通道红线与放样（loft）两条路

- **严禁并行调用任何 MCP 工具**（包括只读预览、`creo_inspect_model` 或多个 `creo_execute_ir`）。Creo Toolkit 严格单通道、不排队；通道忙立即返回 `busy`/`toolkit_busy`（附 `blocking_job_id` 等），**不要循环重提交**——只轮询已接受的 `job_id`（`creo_get_job(job_id, detail="poll", wait_seconds=60)`）。
- **放样原生有两条路；0.105.0 起满足前置条件的 `loft` 节点由 C1 自动走路线 B 的 `loft` op（仍要求运行期常驻回调就绪）**：
  - **路线 A（免常驻回调，优先）**：`creo_new_loft_part`（基于种子新建放样起点零件）。它**只能建新零件首特征**（不能往已有零件插放样），但生成的是普通可编辑零件，后续可用 `creo_execute_plan` 追加 `sketch`/`extrude`/`hole` 或用 `mirror` 合成对称双支件。
  - **路线 B（已有零件内放样）**：`creo_execute_plan` 或 `creo_execute_ir` 计划内的计划 op `{"op":"loft", ...}`（`LoftOp`）。它需要**常驻回调就绪**：先调 `creo_callback_status` 确认 `readiness`/`loft_callable_now`；未就绪时需人工在 Creo Auxiliary Applications 启动回调或配置 `allow_resident_callback_autostart` 后重启 Creo。
  - 互转中 graph 含 `loft` 节点时：满足 C1 条件（恰好 2 个互异更早草图剖面且截面轮廓代表中心同轴（横向偏差 ≤0.05 mm）、平面相互平行且沿首剖面法向严格单调、`interpolation` 省略或为 `straight`、无引导线/闭合/切薄/非合并/非 boss 切除/切线方向控制）时，C1 离线编译为路线 B 的 `loft` 计划 op；不满足时离线报 `GAP_EXT_PRECONDITION_FAILED` 或 `GAP_UNSUPPORTED_SUBMODE`（`native_called=false`）。离线编译通过不等于运行期回调可用：若 `loft` 运行前常驻回调未就绪，Creo 侧预检仍以 `BLEND_CALLBACK_SETUP_REQUIRED` 拒绝（模型零改动），此时先用路线 A 另建放样件装配，或恢复回调后用 `creo_execute_plan` 在现有零件追加 `loft` op。FEAT-232 的受限 `surface_loft` 子集见下节。

## 5. C1 离线确定性自动编译的 35 个节点（自 0.126.0 起；0.125.1 及以前正式版为 34 个）
Profile 1.2.0 的 38 项词表（兼容 Profile 1.1.0 的 36 项与 1.0.0 的 32 项）通过 `validate_profile` **不等于**都能由 C1 零件编译器 `compile_sw_graph` 自动编译。自 `0.126.0` 起 C1 自动编译为 **35/38**（`0.125.1` 及以前正式版为 **34/38**，新增 `FEAT-261` 受限 `mirror_body`）（`0.105.0` base 20 + `FEAT-231` 钣金 3 + `FEAT-232` 补位 3 + `FEAT-233` 自由曲面 4 + `0.109.0` `helix`/`curve_pattern` 2 + `0.122.0` `surface_cut`/`var_fillet` 2 + `FEAT-261` `mirror_body` 1）：

`base` 20 项：`box`, `chamfer`, `circular_pattern`, `combine`, `extrude`, `fillet`, `hole`, `knit_surface`, `linear_pattern`, `loft`, `mirror`, `move_copy_body`, `revolve`, `rib`, `shell`, `sketch`, `surface_extrude`, `surface_planar`, `sweep`, `thicken`；
`FEAT-231` 3 项：`sheet_metal`, `sketched_bend`, `edge_flange`；
`FEAT-232` 3 项：`sketch_3d`, `surface_loft`, `trim_surface`；
`FEAT-233` 4 项：`surface_revolve`, `surface_sweep`, `surface_offset`, `surface_fill`（另扩展 `trim_surface` 直线草图修剪路径）；
`0.109.0` 2 项：`helix`（含 `sweep(path=helix)`→`helical_sweep`）, `curve_pattern`（→`curve_array_extrude`）。
`Profile 1.4.0`（RFC-003 Stage 3）：新增第 40 号节点 `cosmetic_thread`（→ 原生 `ProThread.h` 曲面装饰螺纹，`ΔV=0, ΔA=0`），并支持 `hole.thread`、`hole.points[]`、`arc`/`arc_3point` `driving_radius` 及 `sketch.ref.attach` 参数化关联挂靠。
`Profile 1.5.0`（RFC-004 Stage 3 draft）：新增 `base_brep`（要求 `transfer_tier="hybrid_brep"`，→ `import_geometry(mode="add")` + 上层活特征）；离线支持 `P0-1a`（`draft_angle`/`draft_outward` 四象限 + `flip_side_to_cut`）、`P0-1b`（`end2`/`depth2` + `thin_type="two_direction"` 不等厚组合降级）、`P0-2`（纯净 2D `region_anchors[]` 面积复核）、`P0-3`（`virtual_sharp` 构造点与回滚删点）、`P0-4`（`edgeAnchor.full_loop` + `adjacent_normals`）；`P1-1`/`P1-2b` 不支持子模式返回 `GAP_UNSUPPORTED_SUBMODE`。
`FEAT-261` 1 项（自 `0.126.0` 起交付）：`mirror_body`（受约束降级：① 源 `extrude`/`revolve`/`sweep` 可加实体特征回放镜像且 `merge_solids` 与源 `new_body`/`merge_result:false` 一致时映射 `mirror(kind='feature')`；② `merge_solids=true` 且目标经静态实体追踪（含 `combine`/`boolean_bodies` 消耗 `tool_bodies` 保留目标体、cut 标签别名解析到所属体）证明为当前唯一活动实体时映射整件 `mirror(kind='part')` 合并镜像；③ `BUG-381` 起 `thicken` 体 `merge_solids=false` 且源 `thicken` 为独立对称加厚（`side='both'`、`merge_result=false`）时自动生成“镜像上游源曲面的轨迹/边界草图与截面并用原生 `sweep(mode='surface')`/`surface_fill` 重放镜像片（不依赖 ProMirror 面组镜像：实机验证 `kind='quilt_feature'` 在 Creo 10 走 `PRO_FEAT_SRF_MDL` 报 `ProError -1`，同计划 `kind='feature'` 会被 Python 实体回放适配拦截）+ 镜像裁剪草图/`keep_near_point` + `surface_trim` 重裁 + 对称 `thicken(new_body=True)`”确定性回放，不再建议 `kept_quilt_id` 镜像 `surface_trim` 标签；其余如单边 `thicken` 镜像、源体非独立、多体非加厚选择性镜像保持 Fail-Closed GAP 并附原生上游特征镜像+重裁或分阶段 hint）。

**0.113.0 增强（`FEAT-244`、`FEAT-245`、`BUG-358`）**：
- `fillet(mode="full_round")`：当 `face_sets` 为 3 组单面且均有 `near` 坐标时，自动映射 `[side1, center, side2]` → Creo `[side1, side2, center]` 满圆角；
- `fillet(conic_type=1, conic_rho=...)`：`conic_rho ∈ [0.05, 0.95]` 直接下传原生 `round.conic_rho`（`PRO_ROUND_CONIC_ENABLE`）；
- `mirror(bodies=[0])`：单元素 `bodies` 自动映射整件原生镜像 `{kind:"part"}`（`PRO_PART`）并附 `CROSSCAD_MIRROR_BODIES_AS_PART` 告警（多体选择性镜像仍 fail-closed）。**特征级 `mirror` 的 PTC `ProMirror.h` 边界**：因官方 SDK 禁止将 `PRO_FEATURE` 传给原生镜像接口，特征级 `mirror` 通过 `plan_mirror.py` 回放展开为显式特征（几何等价，回执标注 `mirror_expanded=true`、`feature_level_mirror=false`，模型树无独立 Mirror 特征）；如需原生镜像节点，请使用单主体 `mirror(bodies=[0])` 或原生 `mirror(associative=true)`。
- `mirror(features=[...])`：放开 `revolve`/`sweep`/`linear_pattern`/`circular_pattern` 特征级镜像（`fillet`/`chamfer` 等修饰特征仍 fail-closed）；
- `circular_pattern`：若 `feature`/`features[]` 含 `fillet` 或 `chamfer`，在离线阶段即精准报 `GAP_UNSUPPORTED_SUBMODE`（不再假阳性标为 `compiled`）；
- `FRAME_REF_CONFLICT`：修正基准面法向为 SW/Creo 统一的 Y-up（`front=+Z`, `top=+Y`, `right=+X`），消除合法草图误告警。

**0.114.0 增强（`FEAT-247`）**：
- `sketch_3d`：除单条空间直线外，现已支持**共面多段 `line`/`arc_3point` 链**（拟合平面误差 `<=1e-6 m`）自动降维为 2D 解析平面 `sketch` 并可直接作为 `sweep.path` 消费；非共面 3D 链仍离线报 `GAP_EXT_PRECONDITION_FAILED`。

**0.116.0 增强（`BUG-366`–`BUG-367`、`FEAT-254`–`FEAT-255`）**：
- `sweep`（`BUG-366`）：对平移后严格居中的圆形/同心圆环截面（`hypot(cx, cy) <= 1e-6`）省略 `profile_frame`，使 `elbow_box`/`elbow`/`elbow_45` 等 3 段开放路径免疫 Creo 的 `trajectory_reversed=true` / `requested_frame_not_in_section_plane`（偏心圆与非圆截面仍保留 `profile_frame`）；
- `helix` + `sweep(path=helix)`（`FEAT-255`）：`helix` 同时识别 `reverse_direction` 与 SW `0.26.6` 的 `reverse: true`（同步换算 `helical_sweep` 反向轴 `start_angle_deg`/`handedness`）；`sweep(path=helix, sketch=...)` 支持自定义平面截面草图（法向平行螺旋轴、平面过螺旋起点），编译为 `helical_sweep(frame_mode="constant_normal_follow_axis", profile_frame=...)`；
- `creo_execute_ir`（`FEAT-254`、`BUG-367`）：支持 `response_detail="summary"|"poll"` 与可选 `infer_missing_datum_frames=true`，编译告警提升至顶层 `warnings`，并清理 `GAP_DEFERRED_ASSEMBLY_MATE` 内部 `"M4"` 代号。

**0.119.0–0.120.1 增强（`BUG-369`、`FEAT-257`、`BUG-371`、`BUG-372`）**：
- `0.119.0`：`creo_execute_ir(dry_run=true)` 离线预演、单文件 `creo-analysis/1` 阶段 3B/4B/4C 严格预检与参数绑定、`plan-assembly` 与 `channel.py` Windows 锁重试；
- `0.120.0`：`export_ir_source` `1.3.0` 原生直出多环/交叠 `region_anchors`、纯曲面 `quilts[]` 基准与异步回执 `inertia`，并通过挖掘机履带底盘 5/5 零件 `geometry_verified` + 79/79 实例总装重开验收；
- `0.120.1`：`compact`/`summary`/`poll` 离线拒收输出 `error_summary`/`gap_summary`/`truncated_*_count` 与 `suspected_skeleton_ir=true` 骨架识别提示（< 8 KB）。

- **FEAT-231 钣金子集**：`sheet_metal`（XY 矩形首壁）、`sketched_bend`（顶面 +Y 贯穿线）与 `edge_flange`（单边总高）。首壁后最多一次 90° 成形。优先用 `creo_execute_ir` 新建，折弯自动分阶段保存重载。多段、释放和定制截面离线拒绝，展开长度须独立校核。
- **FEAT-232 补位子集**：`sketch_3d`（单条空间直线）、`surface_loft`（两个仅沿 Z 平移的相同 XY 直线截面）。`trim_surface` 现已扩展为草图裁剪全谱系（见下行 FEAT-233 / BUG-380 说明），不限于图末尾。
- **FEAT-233 扩词子集**：新增四项（`surface_revolve`/`surface_sweep`/`surface_offset`/`surface_fill`）须使用 `crosscad-ir/1.1` 或显式 `profile_version="1.1.0"`（旧输入默认 `1.0.0`）。其中 `surface_sweep` 自 `FEAT-260`（`0.126.0`）起除原「原点 XY 圆 + 沿 +Z 单直线（起点 `[0,0,0]`）」外，新增支持**开放 `line`/`arc` 单链截面**（1–32 段不闭合、不分支、首尾间隙 ≤0.01 mm）沿**任意正交平面内开放 `line`/`arc` 路径单链**扫掠：要求截面草图平面垂直于路径起点切向（`u_axis`/`v_axis` 与切向点积绝对值 ≤1e-3），编译器把截面 2D 坐标精确平移到「路径逻辑起点 + 截面草图 `xdir`/`ydir` 局部系」，输出原生 `sweep(mode="surface")` 并传 `profile_frame` 与 `trajectory_start="start"`，发出 `INLINE_OPEN_CHAIN_SWEEP_SECTION` 告警（截面内嵌、脱离草图关联）。**`trim_surface` C1 子集（`BUG-380` 起）**：`surface_bodies` 已进白名单，可显式指定唯一目标曲面片 id（否则自动从**未被加厚/合并消耗、未被后续裁剪原位替代**的前序曲面片中取唯一候选；候选 >1 时 GAP 报一一对应的 `source_ids` 与 `types`，补 `surface_bodies=["<片id>"]` 即可）。`trim_tool` 为二维草图 id 时，XY 平面片竖直直线工具仍走基准面捷径（`TRIM_TOOL_AS_DATUM`），其余自由曲面片（`surface_sweep`/`surface_revolve`/`surface_extrude`/`surface_fill`/`surface_offset`/`surface_loft`/`knit_surface`/级联 `trim_surface`）与非竖直/闭合样条草图自动走原生 `surface_trim` + FEAT-241 草图帘面展开（`TRIM_TOOL_AS_SKETCH_CURTAIN`），保留 `pick_points[0]` 作为 `keep_near_point`。仅 `mutual=true`、`sew_surface=true`、`keep_or_remove="remove"`、多个 `pick_points` 或无真实图元的工具草图仍 fail-closed GAP。C4 默认沿用旧版，未验证跨端往返。

`0.126.0` 起 `mirror_body` 已纳入受限 C1，剩余 **1** 个非 C1 零件词表节点 `hem`（`tier=GAP-v1`，另有 `GAP_UNSUPPORTED_NODE_V1`；可用 `sheetmetal_closed_hem` 配方或原生钣金命令绕行）通过 Profile 校验后仍会在 C1 编译阶段报 `CROSSCAD_GAP_REJECTED`；装配词表 2 项（`component`, `mate`）走 §6 装配管线。
- **`loft` C1 前置条件**：`profiles` 恰好为 **2 个**互异、严格更早的 `sketch` 节点 id（`LoftOp` 原生上限虽为 20，但 C1 在 P5-B1 仅开放 2 截面）；两截面轮廓代表中心横向偏心 ≤0.05 mm（**同轴**）；各剖面草图平面平行且沿首剖面法向严格单调（偏移差绝对值 >0.0001 mm）；`interpolation` 省略或为 `straight`；`operation` 仅 `boss`（默认）且合并默认实体（`new_body=false`、`merge_result` 非 false）；不支持 `guide_curves`、闭合放样、`thin`、`start/end_tangency` 非 none/default、切向反转或 `interpolation='smooth'`（`start/end_tangent_length` 在 tangency=none 时的 SW 默认值不单独拒绝）。**为何限制同轴 2 截面**：SW v0.17.4 `loft` 工具（`InsertProtrusionBlend2`）无 ruled/直纹参数并忽略 `interpolation`，固定生成非直纹 B 样条放样——SW 2026 ↔ Creo 10 实测 3 截面平行圆体积差 3.93%、5 mm 偏心 2 截面圆体积差 9.66%，而 Creo `straight` 严格等于直纹几何；因此多截面、`smooth` 与偏心截面一律 `GAP_EXT_PRECONDITION_FAILED` 失败关闭。
- **`sweep` C1 前置条件**：恒定截面、无扭转（`twist_ctrl` 仅 `none`/`follow_path`/省略且 `twist_angle`/`twist_turns` 为零）、无 `guide_curves`、无薄壁；`operation` 为 `boss`/`cut`。`path` 必须为严格更早 `sketch` 节点，且草图为单条不闭合、不分支的 `line`/`arc`/`arc_3point` 链（平面路径）。剖面二选一：`sketch`（严格紧邻 `sweep` 的更早草图节点，且剖面平面过路径起点并垂直于路径起点切向，编译器会把剖面图元平移到路径起点局部系并传 `profile_frame`）或 `circular_diameter`（正数米，圆心置于路径起点，与 `sketch` 互斥）。不满足任一条件即离线 `CROSSCAD_GAP_REJECTED`（`native_called=false`）。`compile_sw_graph` 只用于零件图；含 `component`/`mate` 的图走 §6 装配管线。

- **草图 `circle` 半径/直径双兼容**：`profile` 中 `circle` 给 `diameter` 或 `radius`（米）任一即可（两者同时给出时 `diameter` 优先），与源端 `normalize_crosscad_ir` 一致。
- **手写原生 `sweep.profile` 时不要把 IR `kind/cx/cy` 直接塞进去（T5/BUG-375）**：原生草图与扫掠截面实体用 `type` 判别（不是 IR 的 `kind`），圆弧参数用 `center`/`radius`/`start_angle`/`end_angle`（度）/`dir` 或 `three_points`（不是 `cx/cy/x1/y1`）。把 IR `{'kind':'arc','cx':...}` 直接传给 `sweep.profile` 会在提交前被预检拒绝并提示缺 `'type'` 字段。换算示例：IR 截面圆心 `(cx,cy)`（米，在截面草图局部系）先按截面草图 `frame` 换算成相对起扫点 `section_frame.origin_mm` 的局部偏移 `(du,dv)`（单位 mm：`du=(P_center-P_start)·xdir`、`dv=(P_center-P_start)·ydir`），再写原生 `sweep`：
  ```json
  {
    "op": "sweep",
    "label": "visor_surf",
    "mode": "surface",
    "trajectory": "sk_path",
    "profile": [
      {
        "type": "arc",
        "name": "p1",
        "center": [53.27806354, -13.65326475],
        "radius": 54.99966993,
        "start_angle": 165.626453,
        "end_angle": -138.634987,
        "dir": 1
      }
    ],
    "profile_frame": {"u_axis": [0.0, 0.0, -1.0], "v_axis": [0.0, 1.0, 0.0]},
    "trajectory_start": "start"
  }
  ```
  上例即 `FEAT-260` 对眼镜 `sk_visor_prof`（局部圆心）编译出的截面：编译器自动完成相对路径起点 `[0,0,17.335]` 的平移与 `profile_frame` 轴对齐；手工在原生计划里内嵌截面时，`profile` 2D 坐标同样是**相对起扫点 `origin_mm`** 的 `(u,v)` 偏移（写 `profile_frame.origin` 不生效）。
- **D6 `thicken(side="both")` 厚度**：源端 `both` 是两侧各 `T`（总厚 `2T`）；Creo 原生 `thicken` 的 `side="symmetric"` 参数是**总壁厚**，因此 C1 编译自动把 `both` 的原生 `thickness` 置为 `2T`（mm）；`side1`/`side2` 仍传 `T` 对应 `positive`/`negative`。
- **D7 `move_copy_body` 欧拉角对应**：IR `rotate=[rx,ry,rz]`（rad）对应 Creo `geometry_transform.rotation=[degrees(rx),degrees(ry),degrees(rz)]`（deg），Creo 绕固定 `coordinate_system` 轴按 `XROT→YROT→ZROT` 顺序执行（列向量矩阵 `R = Rz·Ry·Rx`），且 `rotation` 分量须在 `(-180,180]` 度内。因 SW 还有 `rot_origin` 支点及 `copy=false` 时先平移后旋转的两步行为，自 `FEAT-237`（0.105.0）起放开单轴旋转（欧拉顺序无关，pivot 折算进平移 `t+(o-Ro)`），多轴同时非零 `rotate` 仍离线报 `GAP_EXT_PRECONDITION_FAILED`（fail-closed）。
- **FEAT-233** 新增四项须使用 `crosscad-ir/1.1` 或显式 `profile_version="1.1.0"`。旧输入默认 1.0.0。只接收直线整周旋转、圆沿直线扫描、单矩形平面填充和沿法向偏移。已有 `trim_surface` 限直线分割矩形并保留指定点一侧。偏移重建独立面，扫描截面与裁剪工具部分参数冻结，须查看警告。C4 默认沿用旧版，未验证跨端往返。
- **C1 多体 `merge_result:false` 与原生重建引用**：`0.108.0`（`BUG-348`）已在 C1 编译器自动将 `extrude`/`revolve`/`thicken` 的 `merge_result:false` 映射为 `new_body:true`。`CROSSCAD_BODY_LABEL_NOT_INDEPENDENT` 静态告警仅在 `boolean_bodies`/`combine` 引用了**不能解析到独立存活实体**的标签时触发；`operation="cut"`（原生 `mode="cut"`）在已有实体上原位切除产生的特征标签属于该体的继承体引用（`ProSolidBodyFeaturesGet` 可解析到所属活动体），引用它**不会误报** `CROSSCAD_BODY_LABEL_NOT_INDEPENDENT`（BUG-385 修复；旧版误报并错误建议给 cut 节点设 `merge_result=false` 已消除）。在 `<=0.107.0` 或切到原生 `creo_execute_plan` 手工重建多体时，仍须给每个独立体显式写 `new_body:true`（`0.106.0` `BUG-341` 已修），并用 `creo_inspect_model(section="bodies")` 核实 body `id`/`label` 后再供 `boolean_bodies` 引用（如 `{"kind":"body","label":"temple_slab"}`）。
- **SW 首尾点重合的普通 `spline` 会被按 C0 夹紧样条插值（0.107.0 实测偏差来源）**：源 JSON `sketch` 的 `spline` 若只是首末点坐标相同（未标 `periodic`），crosscad 会编成“首末控制点重合”的普通夹紧 `b_spline`（起点带 C0 尖角；`0.108.0` `BUG-348` 起发出 `SPLINE_CLOSED_POINTS_CLAMPED` 提示），不等于 SolidWorks 的光滑周期闭合圈。例如 `sk_lens_cut`（8 点首尾重合）被编成 8 控制点夹紧曲线，截面积 `1568.90 mm²`，相对 SW 基线导致镜片体积小 `1.08%/1.11%`、镜框体积大 `1.39%`、`Ixx/Izz` 差 `-1.47%/+1.63%`（超 1% 门槛）。若几何意图是光滑闭合圈且允许调整曲线表达，改用显式 `periodic:true`（`FEAT-240` / `BUG-348`）或重新采样周期拟合点集；若要求严格 100% 复用源曲线，则如实披露该截面差。

## 6. 装配：先 fixed 后配合，分阶段验收

1. **先做固定（fixed）位姿装配，再逐个阶段加配合**，禁止把坐标直接塞进 `"default"` 位姿（`default` 强制对齐装配原点，非零位姿会被拒）：
   - C1 固定编译：`compile_assembly_fixed(graph, part_registry)` 或 `python -m creo_mechdog.crosscad plan-assembly` 生成 `assemble_component`（`placement="fixed"`，显式 3×3 `rotation_matrix`、`rotation_convention="column"`、mm 平移，消除 `transform_13` 行/列重排歧义）。
   - 装配图硬约束：所有 `component` 必须在所有 `mate` 之前（`COMPONENT_AFTER_MATE`）；组件 `source` 必须携带合法 `source.path`（相对路径，禁止绝对路径或 `..`）或包内 `part_key`。
   - **已知限制（纯装配 IR 与内联子装配）**：`creo_execute_ir` 仅编译单零件图；0.115.0（`FEAT-250`）起传入纯 `component`/`mate` 装配 IR 会离线返回单条简洁 `GAP_UNSUPPORTED_NODE_V1`（含 `component`/`mate` 计数与 `creo_new_assembly` + `assemble_component` 指引，不再铺几十条重复噪音）。另源 graph 若把子装配作为无 `source` 的内联 `subassembly_graph` 节点（如 `m6_top_asm.graph.json` 的 `n2`），SW schema 与 Profile 校验都接受，但 C1 `compile_assembly_fixed` 会报 `MISSING_PART_SOURCE`。需先把子装配预建成独立组件并登记 `part_registry` 后再装配父级。
2. **再跑分阶段配合管线**（桥接 `orchestrator/mates_pipeline.py` 或 Creo `compile_assembly_mates`）：
   - 阶段顺序：`1 concentric` → `2 coincident` → `3 distance_parallel_perp` → `4 ext`。
   - 首组件默认接地（grounded），单组件约束上限 20；每个阶段单独生成计划、提交、重载回读校验并核对组件位姿/干涉，失败按阶段回滚，而不是一口气叠全部约束。
3. **D8 Creo 10 实测配合边界**（详见 [MATE_ALIGNMENT_CALIBRATION](../../../../docs/interop/MATE_ALIGNMENT_CALIBRATION.md)）：

| SW `mate_type` | Creo 落点 | M7 状态与边界 |
| --- | --- | --- |
| `coincident` | `mate`（anti_aligned）/ `align`（aligned） | PASS（基准面需显式 `yellow`/`red` 侧别） |
| `concentric` | `insert` | PASS（严格同轴；`coaxial="any"`） |
| `distance` | `mate_offset` / `align_offset`（按 `flip` 与侧别定号） | PASS（基准面 offset 始终沿底层原始法向取号） |
| `parallel` | `align_offset` / `mate_offset` + M3 基线实测间距 | PASS（角度收束 ≤0.01°；勿直接传裸 `"parallel"`） |
| `tangent` | `tangent`（禁止 `coaxial="any"`） | PASS（平面–圆柱实测） |
| `perpendicular` | `perpendicular` | **受限 PASS**：写入成功，但初始 10° 偏角不会自动拉回 0°，仅用于基线已正交的保持 |
| `width` | 对称偏置或 `fixed` 回退 | **近似**：标 `approximated_mate`，结论封顶 `approximated_geometry` |
| `lock` | `lock`（FEAT-225 折叠 `PRO_ASM_FIX`） | PASS（`semantic_lock_as_fixed`，非独立解锁机构锁） |
| `angle` | `angle`（组合约束回读不符） | **GAP**：报 `ANGLE_READBACK_UNVERIFIED_IN_CREO10`，不要用 `parallel` 偏置硬凑角度 |
| `gear` | 无原生映射 | **GAP**：保留 `fixed` 并报 `GEAR_MATE_GAP_V1` |

## 7. 离线 CLI 命令（零 Creo 调用，可在干净目录直接跑）

在已安装当前分支包的环境，或设 `PYTHONPATH=<Creo仓>/src` 后执行（`python` 用对应 venv 解释器）：

```powershell
# 先设置本机输入文件与干净输出目录（python 使用已装当前分支包的解释器，或设 $env:PYTHONPATH="<Creo仓>\src"）
$cleanOut = Join-Path $env:TEMP ("crosscad_ir_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $cleanOut | Out-Null
$graph = "graph.json"          # 改成待编译 graph JSON / .analysis.json 的本机路径
$rawExport = "ir_source.json"  # 改成 export_ir_source 原始导出 JSON 的本机路径

# SW graph / .analysis.json -> Creo 原生 plan 数组（成功 exit 0，GAP/错误 exit 1 且不写 plan）
python -B -m creo_mechdog.crosscad compile $graph --out "$cleanOut\plan.json" --report "$cleanOut\compile_report.json"

# Creo export_ir_source 原始导出 JSON -> Profile graph + 外部几何基准 baseline
python -B -m creo_mechdog.crosscad normalize-creo $rawExport --out "$cleanOut\normalized.graph.json" --baseline-out "$cleanOut\baseline.json"
```

- `<graph.json>` 可用公共契约正样例（如桥接层 `tests/fixtures/positive/01_extrude_boss_cut_midplane.json`）。
- 导出源端特征用只读 plan op（不走独立 MCP 工具名）：在 `creo_execute_plan` 里提交 `{"op":"export_ir_source"}`（默认 `include_history_anchors=true`、`include_constraints=true`、`include_suppressed=true`）；该 op 已注册为只读检查操作，不修改模型 revision。

## 8. 双向版本兼容矩阵、冻结容差与已知限制

### 8.1 双向版本兼容矩阵（P2 对齐 SW v0.17.4）

| 维度 | SolidWorks 侧 | Creo 侧 | 兼容规则 / 守门点 |
| --- | --- | --- | --- |
| CAD 版本 | **SolidWorks 2026**（跨端实机连接未通，见已知限制） | **Creo Parametric 10.0.0.0**（`release_numeric=42`） | 其他 Creo 大版本未做跨版本验收门槛（DEV-140） |
| 软件包版本 | `MCP_Solidworks_Mechdog` **0.17.x**（P2 对齐主线 `v0.17.4` @ `eb537e5`；旧 `0.9.x` 分叉线已放弃；实机联调亦覆盖至 `v0.26.x`） | `MCP_CREO_MechDog` **0.120.1**（crosscad 首发于 `0.104.0`，`creo-ir/1.0` 已于 `0.112.0` 移除） | 版本以各仓 `VERSION` / `version.py` 为准 |
| IR `schema_version` | 包导出 `crosscad-ir/1.0`；`normalize_crosscad_ir` 兼容 `crosscad-ir/1.0` / `0.8.0-mechdog-draft` / `1.0.0`（v0.17.4 已无 `SCHEMA_VERSION_POLICY`） | `ALLOWED_SCHEMA_VERSIONS={"crosscad-ir/1.1","crosscad-ir/1.0","0.8.0-mechdog-draft"}`（另有单文件信封 `creo-analysis/1`；旧 `creo-ir/1.0` 已于 `0.112.0` 移除并返回 `IR_SCHEMA_VERSION_REMOVED`）；C4 默认发 `crosscad-ir/1.0` | Creo Profile 是白名单唯一权威守门人；未知版本一律离线拒收（D16） |
| 交换 Profile / 矩阵 | SW 49 项 | 1.0 保留 32 项，1.1 草案 36 项，尚待桥接契约对齐 |
| 单位与角度 | 米 / 弧度（`circular_pattern.angle_deg` 例外用度） | 边界 ×1000 转 mm、度 | 唯一例外 D9；circle 兼容 `radius`/`diameter` |
| 基准与几何基线 | 双格式：① `.analysis.json`（`artifact.ir` + `recipe.mass_properties` + `recipe.bbox`）；② `crosscad-package/1`（`parts/<key>.ir.json` + `<key>.baseline.json`：`tight_bbox_m`/`center_of_mass_m`/`inertia_product_sign`/`bbox_method`/`bbox_is_conservative`） | `export_ir_source` → `normalize_creo_ir_source` 产出 graph + 外部 baseline（`bbox.basis="tessellated_solid_union"`） | 紧包络标签（含 `solidworks_GetExtremePoint_tight (faces<=300)`）归一为 `extreme_point`；`body_box*`/`body_box_conservative` 或 `bbox_is_conservative=true` 判跨口径 `UNKNOWN`；非零惯性积缺 `inertia_product_sign` 拒过 |
| 互转离线门禁 | SW v0.17.4 `main` 无 `scripts/crosscad_offline_gate.py`；桥接层自动回退调用 SW 既有离线单测入口并断言前后工作树干净 | `tests/unit/test_crosscad_*.py` + `tools/check_doc_links.py` + `tools/check_doc_drift.py` + `tools/check_worktree_clean.py`（纯 MIT，不引用 SW 代码） | 跨仓双端校验只在独立桥接层 `crosscad_bridge/tests/` 以隔离子进程运行 |

### 8.2 几何对比容差（SW 2026 ↔ Creo 10 噪声底已标定并冻结；P3 分支）

`src/creo_mechdog/crosscad/baseline.py` 当前生效阈值如下（对比对象均为物理惯性主矩/主轴，惯性积符号由 `inertia_product_sign` 归一）：

| 指标 | `core_strict`（`DEFAULT_CORE_TOLERANCES`，严格档） | `approximated`（`APPROX_TOLERANCES`，近似档） | 单位 |
| --- | ---: | ---: | --- |
| `volume_rel` 体积相对误差 | `1e-4`（0.01%） | `2e-3`（0.2%） | 相对值 |
| `surface_area_rel` 表面积相对误差 | `1e-4` | `3e-3` | 相对值 |
| `bbox_abs_m` 包围盒偏差 | `1e-5`（0.01 mm） | `5e-5`（0.05 mm） | 米（m） |
| `cg_dist_m` 质心距离 | `1e-5`（0.01 mm） | `5e-5`（0.05 mm） | 米（m） |
| `principal_inertia_rel` 主惯性矩相对误差 | `1e-4` | `2e-3` | 相对值 |
| `principal_axis_deg` 主轴夹角 | `0.01` | `0.5` | 度（deg） |
| `principal_degeneracy_rel` 主轴退化判据 | `1e-3` | `1e-3` | 相对值（主轴近简并时跳过该轴方向比较，只比特征值） |

**冻结状态必须如实表述**：上述阈值已作为代码常量锁定并用于判定（`volume`/`area`/`bbox`/`cg`/`principal_inertia` 任一 `UNKNOWN` 或超差即判失败，或 `METRIC_UNKNOWN`/`failed`；`approximated` 节点存在时结论封顶 `approximated_geometry`）。在 P3 分支 `codex/crosscad-p3-live-interop` 上，**跨 CAD 噪声底已用真实 SW 2026（API `34.0.0`）↔ Creo 10 完成标定并冻结**：`CALIBRATION_METADATA.status = "calibrated_sw2026_creo10"`（`multiplier=3.0`、`sw_version="34.0.0"`、`creo_version="Creo Parametric 10.0.0.0 (release_numeric=42)"`、`frozen_strict_tolerances` 非空），12/12 代表件双端实机导入 STEP、保存重载与原生测量全部成功；跨内核最大噪声为 `volume_rel=8.79e-8`、`surface_area_rel=3.11e-9`、`bbox_abs_m=1.373e-6 m`、`cg_dist_m=2.25e-9 m`、`principal_inertia_rel=2.54e-7`、`principal_axis_deg=5.26e-6 deg`，3 倍噪声均低于 §8.2 建议阈值，故冻结严格容差数值不变。标定报告见外部桥接目录 `crosscad_bridge/reports/p3/noise_floor_calibration_sw2026_creo10.json`（`native_executed=true`、`saved_reloaded=true`）。该标定随 P3 分支提交追溯，合入主干并正式发版后方对正式版用户生效。其余冻结几何阈值：草图 frame 正交 `1e-6`、组件矩阵正交/`det` `1e-5`、假锚点模长 `1e-12 m`、微缝焊接 `1e-5 m`、默认锚点匹配 `DEFAULT_ANCHOR_TOL_MM=0.5 mm`、width 对称容差 `0.01 mm`。

### 8.3 当前已知限制与实机边界（基线 0.126.0，含历史联调边界）

1. **真 SW 2026 跨端腿与噪声底状态**：历史 M6 阶段 `blocked_not_installed` 的根因是本机尚未安装 SolidWorks 及 `localhost:5001` 执行服务；P3 阶段安装 SW 2026 后还发现全新安装默认零件模板指向不存在的 `零件.prtdot` 导致 STEP 导入 `OpenDoc6` 报错 2097152，已通过显式指向本机实际存在的 `gb_part.prtdot`/`gb_assembly.asmdot` 模板解决。P3 已完成真实 SW 2026 ↔ Creo 10 跨内核噪声底标定（`calibrated_sw2026_creo10`）、双向实机建模、`final_reload` 保存重载与双跳往返回归（报告归档于外部桥接目录 `crosscad_bridge/reports/p3/`，均带 `native_executed` 与 `saved_reloaded` 回执字段），并随 `0.104.0` 正式版发布；M6 历史自回环数据仍只代表当时自回环证据，不回溯改写。
2. **SW v0.17.4 两个已知跨端边界（实机确认，SW 仓保持只读）**：① `crosscad_package` 包内 `<key>.baseline.json` 从 `save_analysis` artifact 提取的 `center_of_mass_m` 与 `inertia_com_kg_m2` 为 `null`，跨内核判定应以重载 `.SLDPRT` 的 `analyze_model`（精度 9）实测基准为准；② `server.py::_evaluate_crosscad_tier` 用裸名 `faces/edges/vertices` 匹配验证引擎输出的 `topology.faces` 等指标名，导致仅拓扑面边点计数差异（跨内核面合并/周期面缝合差异）也被误判 `crosscad_verdict="failed"`，编排器保留 SW 原始回执并在本地按 SW 原设计规则透明重算四档结论。其余边界：
3. **C1 自动编译为 **35/38** 节点（自 `0.126.0` 起含 `FEAT-261`；`0.125.1` 及以前正式版为 34/38）**（见 §5），`loft`/`sweep` 在满足 §5 前置条件时自动编译（`loft` 运行期仍需常驻回调就绪），超条件的高级选项仍走 `creo_execute_plan` 两条路或扩展管线；内联无 `source` 子装配在固定编译报 `MISSING_PART_SOURCE`。4. **SW 分支对齐状态（R12）**：已对齐 SW 主线（实机验证覆盖至 `v0.26.10` / `v0.26.0` 导出 IR 及历史 `v0.17.4` 双 schema 兼容）。SW 后续发版后仍须重跑桥接 R12 契约与指纹检查。
5. **历史 M3/M4 包装配方言**：桥接历史包 `assemblies/*.ir.json` 使用 `source:{"part_key":...}`，Creo Profile 与 `compile_assembly_fixed`（fixed + 配合延后）接受，但当前 SW `ir_schema.validate` 要求 `source.path` 会拒收这些历史包件（共 10 个；零件 24 个解包后双端全过）。跨仓交换正式包以 `source.path` 相对路径规范为准。
6. **D19（`creo-ir/1.0` 已退场）**：已于 **`0.112.0`（`FEAT-236`）正式移除执行路由**，传入 `schema_version="creo-ir/1.0"` 直接离线拒收并报 `IR_SCHEMA_VERSION_REMOVED`；下节对照表仅保留用于历史文档迁移参考。

## 9. `creo-ir/1.0` 30 节点与 `semantic_ref` 迁移对照表（C2）

### 9.1 30 个 legacy 节点对照

C1 列说明：「Core」= C1 自动编译直通；「词表内非 Core」= Profile 认识但 C1 报 GAP，改走 plan；「映射/拆写」= 需改写结构；「无直通」= 需 `creo_execute_plan`。

| Legacy `creo-ir/1.0` 节点（30 种） | MechDog Profile / 互转写法 | C1 状态与要点 |
| --- | --- | --- |
| `box` | `box` | Core（宽深高单位 m） |
| `sketch` | `sketch`（必填 `frame`） | Core（`profile` 米制，`arc`→`arc_3point` 或带 `dir`） |
| `extrude` | `extrude` | Core（`operation="boss"/"cut"`，`depth` 米或 `end`） |
| `revolve` | `revolve` | Core（`angle` 弧度，轴线 `axis`/`axis_ref`；0.115.0 `BUG-362` 修复后**实体与曲面** `revolve` 均在深拷贝 `raw_operations` 之前将 `axis` 的 2D 线段写入或原地提升共线 `construction:true` 为 `centerline` 实体，避免 `REVOLVE_SKETCH_POINTS_DISTORTED`；0.114.0 旧版实体 `revolve` 曾因注入顺序滞后漏写） |
| `hole` | `hole` | Core（`diameter` 米；`point+axis` 或 `on.datum+center`） |
| `round` / `fillet` | `fillet`（`round` 名称统一映射为 `fillet`） | Core（`radius` 米，`edges[]` 几何锚点） |
| `chamfer` | `chamfer` | Core（`distance` 米，`distance_distance` 需 `distance2`） |
| `shell` | `shell` | Core（`thickness` 米，`remove_faces` 锚点） |
| `draft` | `extrude.draft_angle`（拉伸拔模）或独立 plan op `{"op":"draft", ...}` | 词表外：拔模斜角并入 `extrude`（弧度，C1 按拔模字段处理）；独立拔模用 plan |
| `rib` | `rib`（紧邻 `sketch`） | Core |
| `mirror` | `mirror` | Core（`plane.datum` 或 `plane.face` 锚点，`features`） |
| `mirror_body` | `mirror_body`（无 legacy 同名节点） | C1 受限直通（`FEAT-261` + `BUG-381` 扩展）：源 `extrude`/`revolve`/`sweep` 特征回放镜像（`merge_solids` 匹配）、经静态追踪证明唯一存活实体时的 `merge_solids=true` 整件合并镜像（支持 `combine` 产物及 cut 标签），以及独立对称 `thicken`（`merge_result=false`, `side='both'`）`merge_solids=false` 的上游源曲面镜像+镜像草图重裁+对称加厚确定性回放；其余 Fail-Closed 并给原生上游特征镜像+重裁 hint |
| `linear_pattern` | `linear_pattern` | Core（`direction` 限 `x`/`y`/`z`，`spacing` 米，`count>=2`） |
| `axis_pattern` | `circular_pattern` | Core（`axis.datums` 两个互异基准名，`angle_deg` **度数**，`count>=2`） |
| `datum_plane` | `sketch.frame` 解析平面 / `ref.datum`（`front`/`top`/`right`）或平面锚点 | 拆写：36 词表无独立基准面节点，直接写入 `frame.origin/xdir/ydir` |
| `datum_axis` | `revolve.axis` / `hole.axis` / `circular_pattern.axis.datums` | 拆写：坐标轴直接写入消费字段；需持久基准轴时走 `creo_execute_plan` |
| `datum_csys` | `sketch.frame`（`origin`+`xdir`+`ydir`） | 拆写：坐标系以草图局部坐标架表达 |
| `datum_points` | `sketch` 内 `point` 图元或 `hole.point` | 拆写：以草图点图元/孔位 3D 点表达 |
| `curve_from_points` | `sketch_3d`（`profile` 内 `point`/`line`/`spline`/`arc_3point`） | C1 受限直通（`FEAT-232` 单段空间直线；`0.114.0` `FEAT-247` 共面多段直线/3 点弧链降维为 2D 解析平面草图）；非共面 3D 链离线报 GAP，改走 `creo_execute_plan` |
| `project_curve` | 无直通词表节点 | 无直通：用 `creo_execute_plan` 投影曲线 op |
| `sweep` | `sweep`（`sketch`+`path` 或 `circular_diameter`+`path`） | P5-B1 起满足 §5 前置条件时 C1 自动编译（`0.116.0` `FEAT-255` 另支持 `sweep(path=helix, sketch=...)`），否则 `GAP_EXT_PRECONDITION_FAILED` 后改走 `creo_execute_plan` |
| `surface_loft` | `surface_loft`（≥2 个 `sketch`） | C1 受限直通（`FEAT-232` 两个仅沿 Z 平移的相同 XY 直线截面精确转曲面拉伸并告警）；其余自由放样报 GAP，走 `creo_execute_plan` / 常驻回调 |
| `surface_trim` | `trim_surface` | C1 受限直通：§5 的 XY 矩形 `surface_planar`/`surface_fill` 直线裁剪及级联基准面裁剪，`0.122.0` 起解除 `BUG-115` 同计划末尾限制，支持级联 `trim_surface → knit_surface → solidify/thicken`；目标是 `surface_sweep` 等自由曲面或多前序片未指名时保持离线 GAP（`BUG-373` 精确区分候选不唯一与目标类型超子集并给原生 `surface_trim` hint），其余走 `creo_execute_plan` |
| `surface_cut` | `surface_cut`（`crosscad-ir/1.2` / Profile `1.2.0`） | Core（`0.122.0` 新增）：映射为 `solidify(mode="cut", reference={"kind":"quilt_feature","label":surface}, side=...)` |
| `var_fillet` | `var_fillet`（`crosscad-ir/1.2` / Profile `1.2.0`） | Core（`0.122.0` 新增）：映射为 `round(variable_radii=..., references=..., transitions=...)` |
| `quilt_merge` | `knit_surface` | Core（`surfaces` 引用更早曲面节点） |
| `surface_offset` | `surface_offset`（`crosscad-ir/1.1`） | C1 受限直通（`FEAT-233` 沿法向偏移重建独立面并告警）；超子集报 GAP，改走 `creo_execute_plan` 曲面偏移 op |
| `surface_fill` | `surface_fill`（`1.1` `FEAT-233`）/ `surface_planar`（`1.0`） | Core / C1 受限直通（单矩形平面闭合草图填充；3D N 边非平面补洞仍需走原生受限评估） |
| `surface_revolve` | `surface_revolve`（`crosscad-ir/1.1`，无 legacy 同名节点） | C1 受限直通（`FEAT-233` 直线轮廓整周旋转）；超子集报 GAP，改走 `creo_execute_plan` |
| `surface_sweep` | `surface_sweep`（`crosscad-ir/1.1`，无 legacy 同名节点） | C1 受限直通（`FEAT-233` 圆沿 +Z 直线扫描；`FEAT-260` 开放线弧截面链沿平面开放线弧路径链且截面平面垂直路径起点切向）；超子集报 GAP，改走 `creo_execute_plan` |
| `helix` / `helical_sweep` | `helix` + `sweep(path=helix)`（`0.109.0` 新增） | C1 32/36 自动编译为 `helical_sweep`（`0.116.0` `FEAT-255` 兼容 `reverse: true` 与自定义截面） |
| `curve_pattern` | `curve_pattern`（`0.109.0` 新增） | C1 32/36 自动编译为 `curve_array_extrude` |
| `surface_round` | 无直通词表节点 | 无直通：改走 `creo_execute_plan` 曲面圆角 op |
| `thicken` | `thicken` | Core（引用更早 `knit_surface` 等曲面） |
| `solidify` | 曲面增厚用 `thicken`；闭合曲面直接成实体改走 plan `solidify` | 部分映射：`thicken` 为 Core；quilt→solidify 语义不同需区分 |
| `boolean_bodies` | `combine` | Core（`main_body` / `tool_bodies` 等按编译器字段映射并集/切除/交集） |

### 9.2 `semantic_ref` 选择器对照（单位与字段差异）

| Legacy `creo-ir/1.0`（mm） | MechDog Profile 几何锚点（m） | 差异与注意事项 |
| --- | --- | --- |
| `bbox_mm: {min:[...], max:[...]}` / `bbox_mode`（contains/match） | `near: [x,y,z]`（米） | crosscad 用**具体采样点**（米制）定位最近面/边，而非包围盒窗口；无 `bbox_mode` 字段 |
| `normal` + `normal_mode` + `normal_tolerance_deg` | `dir`（单位向量）+ `kind` | `dir` 表示期望法向/轴向（local 系），无独立 `normal_tolerance_deg` 键 |
| `length_mm` + `length_tolerance_mm` / `length_range_mm` | `length`（米，正数） | 数值 ×0.001 转米；crosscad 锚点无 `length_tolerance_mm`/`length_range_mm` 同名字段 |
| `area_range_mm2` / `radius` | `radius`（米，正数） | 圆柱/孔半径直接用 `radius`（米）；无 `area_range_mm2` 键 |
| `adjacent_normals: [[nx,ny,nz],...]` | `adjacent_normals`（同名） | 多重集语义一致，配合 `near` 缩小候选 |
| `target: "surface"/"edge"/"curve"`、`feature` | `kind`（`plane`/`cylinder`/`cone`/`sphere`/`line`/`circle` 等）+ 图上下文字段 | 不暴露内部面/边序号 `face_index`/`edge_index`（跨内核拓扑顺序不可信） |
| 严格容差匹配诉求（`bbox_mode`、容差框、精确公差带） | 无同形字段时改走 `creo_execute_plan` `edge_filter`（`creo-ir/1.0` 已于 `0.112.0` 退场，不再可用） | 不要硬把 `bbox_mm` 塞进 crosscad graph（会被当未知字段或失去窗口语义） |

## 10. 契约与规范索引

- **自由曲面与镜像桥接路线（0.127.0 分支 BUG-380/381 起大部分已内建进 C1）**：`trim_surface`（含 `surface_sweep` 自由曲面片 + 闭合 B 样条草图工具）与独立对称 `thicken` 体的 `mirror_body(merge_solids=false)` 自 BUG-380/381 起可直接在 C1 离线编译通过。若节点仍因超子集（如单边 `side1`/`side2` `thicken` 镜像、源体非独立、多体选择性非特征体镜像）撞 C1 GAP，优先按包内 `.stages.json` 或原生 `creo_execute_plan` 分阶段执行（`verify_mode="final_reload"`）：**镜像裁剪后的曲面片首选“镜像上游未裁剪源曲面特征”** `mirror(references=[{'kind':'feature','label':'<上游源曲面 label>'}], keep_original=True)`（同计划直接传 `quilt_feature`/`feature` 指向 `surface_trim` 标签会被 `BUG-374` 预检拒绝，因为 trim 原位重裁不拥有独立 `PRO_QUILT`），再用镜像面对称变换后的工具草图（或基准面/曲线工具）对新镜像片跑 `surface_trim(..., keep_near_point=[镜像后选留点])`，最后 `thicken(..., new_body=True)`；只有在源特征已无法简单一步对称重放时，才在后续独立作业按前序 `surface_trim` 回执的 `kept_quilt_id`/`result_quilt_id` 用 `mirror(references=[{'kind':'quilt','id':<kept_quilt_id>}])` 引用当前片。严禁传 `mirror(references=[{'kind':'body',...}])` 或 `scope`（schema 直接拒绝）。也不要在同一整图 IR 上反复重试超 3 轮。（历史 0.107.0 太阳镜分阶段实测证据：草图编译 job `46a91e097743477fa73c5f24a8ab681d`，三阶段 job `a62d951a75a646ca838312f022e56e92` / `f0af6501b9be4b829882c9bbdf15f162` / `f8f617bdf6044cdd922408ce6d44fbb9`，成品 `bodies=3`、保存重载全通过。）
- 规范单一事实源：[MECHDOG_EXCHANGE_PROFILE.md](../../../../docs/interop/MECHDOG_EXCHANGE_PROFILE.md)
- D8 配合真值表：[MATE_ALIGNMENT_CALIBRATION.md](../../../../docs/interop/MATE_ALIGNMENT_CALIBRATION.md)
- 38 节点映射矩阵：`src/creo_mechdog/contracts/mapping_matrix.json`
- 跨仓 R12 全量双校验与一键漂移复查：独立桥接层 `crosscad_bridge/README.md` 与 `crosscad_bridge/reports/m7/`《M7 发布检查单与版本兼容矩阵》。
