# 装配位姿、13 元组、手性镜像件与组件阵列（assembly）

基线 0.103.0（含 `FEAT-225` `component_constraints` `lock`/`fixed` 语义别名折叠为 `PRO_ASM_FIX`、`FEAT-220` 装配替换/重绑、`FEAT-212` 装配 `obb_corners_bounding_box_mm` 跨 CAD 包络对账口径、`FEAT-213` `placement="fixed_with_constraints"` 与 `component_constraints(preserve_fixed_pose=true)` 权威位姿+配合记录；此前 0.90.0 含 `BUG-312` SO(3) 组件阵列、`FEAT-183` `transform_13` 与手性诊断）。汇总自 23 份跨软件建模说明书（18/23 含 13 元变换、13/23 含装配阵列、9/23 含子装配、7/23 含镜像组件/手性件）。

## 13 元组位姿直传（`transform_13`，FEAT-183）

- 跨软件规格书（如 SolidWorks `MathTransform.ArrayData`）给出 13 个数 `[r00,r01,r02, r10,r11,r12, r20,r21,r22, tx,ty,tz, scale]`。
- **0.90.0 起直接传 `transform_13`**（无需手写拆矩阵脚本，也**无需手工转置**）：
  - **行向量约定（默认 `rotation_convention="row"`）**：MCP 默认公式为 `p_parent = p_local * M + T`（`transform_13[0:9]` 按行主序排为 `M`，矩阵行 = 局部轴在装配系的方向），与 SolidWorks `MathTransform.ArrayData` 表格一致，13 元组原值直接可用。注意：若来源 JSON 标明 `transform_convention="column-major"`（`R[i][j]=t[3*j+i]`）且公式为 `p_parent = R · p_local + T`，直接传 `transform_13=t` + `rotation_convention="row"`（或手动转置为 `rotation_matrix=R` + `rotation_convention="column"`），切勿把列主序 13 元组直接配 `rotation_convention="column"`（会转置 `R`）。
  - **强制落位前 `row` vs `column` 与质量加权 CG 自检（0.103.0/0.119.0 血泪红线）**：部分源自 SolidWorks 的 JSON/IR 实为**列向量约定**，且展平总装叶件偶尔会出现“多加一次父子装配原点平移”缺陷——**总装体积闭合 + 用同一套公式算出的预期质心与 Creo 实测质心一致，完全无法分辨矩阵是否转置或叶件是否整体错位**！落位前必须：(1) 调 `crosscad.audit_assembly_transforms_against_recipe(asm_graph, asm_recipe, part_baselines)` 同时比对 `row_major` 与 `column_major` 的**质量加权质心**（注意排查 `density_non_uniform`，例如 `楼板=1190` vs 其余 `1000 kg/m³`，切勿混用体积加权 CG）；(2) 若体积闭合但双约定 CG 均超差，立即排查 `SUSPECTED_UNCOMPOSED_SUBASSEMBLY_TRANSFORM`；(3) 挑 1 个 `R != R^T` 的非对称件用孔/面锚点核对相邻件配合。
  - 默认 `transform_13_length_unit="m"`（自动将 `tx,ty,tz` 乘以 `1000` 转为 mm）；若已是 mm 则显式传 `"mm"`。
  - 若来源表为列向量乘法（**`P_root = A · P_local + T`**，即使说明书把 3×3 矩阵 `A` 按“行主序”展开成 9 个数，只要点是右乘列向量），必须传 **`rotation_convention="column"`**（默认 `"row"` 是左乘行向量 `P_root = P_local · R + T`）；若平移单位已是 mm 须显式传 `transform_13_length_unit="mm"`。
  - 若来源表只保留 4–6 位小数（正交残差 `1e-6 ~ 1e-4`），同步传 `rotation_input="orthonormalize"`（Gram-Schmidt 清理至 `1e-16` 再过 Creo 10 的 `1e-7` 门禁）。
  - `scale`（第 13 项，下标 12）必须为 `1.0`；`transform_13` 与 `rotation`/`rotation_matrix`/非零 `translation` 互斥。

## `det = -1` 手性镜像件（`CHIRAL_MIRROR_TRANSFORM`）

- Creo 装配禁止非法反射矩阵（`ProAsmcompAssemble` 严格要求 `det = +1`）。
- 0.90.0 起传入 `det ≈ -1` 矩阵会立即报 `CHIRAL_MIRROR_TRANSFORM` 并给出修法。
- **正确做法**：绝不要靠转置或改写行符号强行凑 `det=+1`（那会变成另一姿态）；必须另建镜像零件 `.prt`（`mirror(references=[{"kind":"part"}], keep_original=false)` 或镜像草图重建），再用 `det=+1` 旋转矩阵装配。
- **例外辨析**：部分规格书标注 “180° 旋转不是镜像（`det=+1`）”，直接装配同一 `.prt` 即可；`MirrorComponent`（手性相反，`det=-1`）才必须拆镜像件。

## 装配组件阵列（`assembly_pattern`，BUG-312）

- 0.90.0 已修复旧版“欧拉角线性相加”与“丢弃 `rotation_matrix`”缺陷：
  - `mode="circular"` 使用精确 Rodrigues SO(3) 矩阵合成（`R_inst = R_base @ R_step`），保证任意倾斜轴与非零基础姿态均严丝合缝且正交误差 `< 1e-14`。
  - 支持 `full_circle=true`（自动 `360/count`）或 `total_angle_deg`（含首尾端点 `total/(count-1)`），与显式 `increment_deg` 互斥。
  - 支持 1-based `skip_instances`（例如 `[3]` 跳过第 3 个工位，至少保留 1 个实例）。
  - `mode="linear"` 完整保留 `rotation_matrix` 及 `rotation_convention`/`rotation_input`/`orthonormalized`。

## 大装配分批与双阶段验收

- **分批落位**：组件较多（>10 件）时按每批 **5–8 个** 提交 `creo_execute_plan`，斜置件（非 90° 整数倍）单独核对 `component_bounds` 与质心。
- **路径与约束**：`placement="default"` 仅限单位位姿原点对齐，传位姿必须用 `placement="fixed"`（或 `"packaged"`）；`fixed` 优先于复杂 `constraints` 复现跨软件 13 元组精确姿态。
- **首件约束**：多组件装配时首件用 `fixed`（或 `default`），不要以 `packaged` 作为首件。
- **两阶段验收**：
  1. **位姿层**：用各零件实测质心 × 回读 `transform` 计算装配质心，与总装质心对比残差 `< 0.01 mm` 即证明位姿零误差。
  2. **干涉与体积层**：`creo_check_interference` 直接返回组件业务 `label`/`source_model_id`；总装体积应精确等于各零件体积之和（11 位有效数字闭合）。
- **子装配与零件缓存（0.102.0 `FEAT-220`）**：修改子零件 `.prt` 后，对装配调用 `creo_regenerate(reload_components=true)` 刷新同 `source_model_id` 的新 revision 快照；若子零件是用 **`replace_if_exists=true`** 重建（产生了新 `model_id`），直接调 `creo_regenerate(reload_components=true, rebind_by_name=true)`（或传 `component_source_overrides={"finger_1": new_id, ...}` / `{old_source_id: new_id}`）即可原地重绑并刷新所有实例，保留全部位姿与约束；需要覆盖重建同名装配时 `creo_new_assembly(model_name=..., replace_if_exists=true)` 同样生效。
- **嵌套子装配原生打包、叶级干涉身份与 `memory` 回滚边界（0.114.0 `BUG-359`/`BUG-361`；0.115.0 `FEAT-251`；0.116.0 `BUG-368`）**：`creo_export_model(format="native_bundle", response_detail="summary")` 递归通过 `component_aliases` 打包全部嵌套子装配及其 `.prt` 闭包；异步 `creo_get_job(detail="summary"|"poll"|"compact")` 均保留 `result.native_bundle` 与不完整 `warning`。`creo_check_interference` 自 0.116.0 `BUG-368` 起对嵌套子装配额外返回 `nested_label_path`、`leaf_component_label`、`leaf_source_model_id`、`leaf_source_revision`（保留 `label=null` 与 `top_component_label` 不误绑）。另外，已有保存基线的模型经 `verify_mode="memory"` 修订后若切回 `final_reload` 失败，会因内存特征数超前于旧 `part_file` 而拒绝回滚（`Saved feature/body count changed`），`compact` 模式下建议分批装配全程用 `verify_mode="final_reload"` 或合并单批提交。
- **重名组件无需 ALIAS 复制**：MCP 按 `source_model_id` 引用组件，不存在按文件名解析的歧义；跨软件 TXT 附录里的同名零件 ALIAS（如火星车总装 A04 的顶层 `tyre`/`motor`）直接复用同一 `source_model_id` 即可，无需复制零件。

## 组件命名与身份（`C_*` 物理副本名、`label` 与 `source_model_name`）

- **为什么装配树里组件 `model_name` 是 `C_<十六进制>_<序号>`？** `assemble_component` 为避免跨装配/跨版本同名零件冲突并保持独立快照绑定，会为每个组件建立受管物理副本模型，其内部模型名形如 `C_2B534CDCAB74460D_0`。这是**正常的受管命名机制，不是零件损坏或被改名错配**。
- **该读哪个名字认零件？**
  - `label`：`assemble_component` 绑定的业务标签（如 `c_001` 或规格书实例名）；多标签/未绑定记录上 `label` 为 `null`，看 `labels`/`bindings`。
  - `source_model_name`（BUG-412 起）：该组件 `source_model_id` 指向的**本机源零件的 `model_name`**（例如 `cmx_mx_down_pcb`），由服务端在查询时按 `source_model_id` 缓存解析；读取失败、`multi`/`unlabeled` 绑定时为 `null`。`creo_list_components` 与 `creo_inspect_model(detail="full", section="components")` 都返回该字段，`fields` 白名单同样支持 `source_model_name`。
  - `model_name`：保留原生物理副本名（如 `C_...`），用于和 Creo 原生会话模型/窗口对应；`source_model_id` + `source_revision` 仍是身份强绑定键。
- **与交付包 README 中“原始模型名”的区别**：跨机交付包 README 表格里写的原始 CAD 模型名（如 `MX_DOWN`）是制作机历史内部名；本机按 `creo_new_part` / 原生计划重建的源零件名（如 `cmx_mx_down_pcb`）才是本机 `source_model_name`。跨机对账请以交付包 `part_key` / `component_part_keys` / `label` 与本机 `model_id` 映射表为准，再用 `source_model_name` 辅助人读核对。

## 跨 CAD 装配包络对账口径（`obb_corners_bounding_box_mm`，FEAT-212 / 0.99.0）

- Creo `bounding_box_mm`（`solid_face_tessellation`）对每个组件的所有三角化实体顶点执行完整旋转+平移矩阵变换后求极值，是**真实紧致几何 AABB**（例如圆柱绕自身对称轴转 5.11° 半径不变，不会横向变宽）。
- SolidWorks `GetBox` 口径则是取每个组件局部 AABB 的 **8 个角点** 经旋转矩阵变换后求并集，对旋转圆柱/管件会产生 `cos θ + sin θ` 的角点扩张（如转 5.11° 放大约 1.085×）。
- **0.99.0 起**，装配检测同时返回 `bounding_box_mm`（真实紧致几何 AABB）与 `obb_corners_bounding_box_mm`（8 角点 OBB 变换并集，兼容 SolidWorks `GetBox` 对账）；位姿正确性以质心闭合与 `bounding_box_mm` 为准，跨软件 TXT 包络对账可核对 `obb_corners_bounding_box_mm`。

## 权威固定位姿 + 非求解配合记录（FEAT-213 / 0.99.0）

- 跨软件 TXT 常要求「位姿一律以权威 `transform_13` 为准，同时保留装配树中的配合关系（mate/align/insert 等）」。
- **0.99.0 起**支持两种方式在锁死 `PRO_ASM_FIX` 权威位姿的同时写入非求解（`PRO_ASM_CONSTR_ATTR_INACTIVE`）配合记录，既保证零位姿漂移，又可在 Creo 装配树与 `creo_inspect_model(section="components")` 中完整回读（带 `inactive: true`）：
  1. 装配落位时一步完成：`assemble_component(..., transform_13=..., placement="fixed_with_constraints", constraints=[...])`；
  2. 对已有 `fixed` 组件追加/替换记录性配合：`component_constraints(component=..., preserve_fixed_pose=true, constraints=[...])`；
  3. **全 `fixed` 装配与 `lock` 配合（0.103.0 `FEAT-225`）**：若上游装配表全部组件本就带权威 `transform_13` 且 `fixed=true`，直接 `placement="fixed"` 落位即可保证位姿/质心/包络/干涉全部精确，冗余配合记录属于可选可追溯信息；如需记录 SolidWorks `lock` 配合，`component_constraints` / `fixed_with_constraints` 现已直接接受 `{"type": "lock"}`（或 `"fixed"`，无需面引用），原生自动折叠为 `PRO_ASM_FIX` 并在回执输出 `lock_as_fixed=true` 与 `lock_constraint_count`，同组其余 mate/insert 配合自动标为非求解 `PRO_ASM_CONSTR_ATTR_INACTIVE`。

## 跨软件 SW 配合映射与自动绑定（0.160.0 / `BUG-426`）

- **语义配合映射表**（`AssemblyConstraint` 直接接受以下语义名并归一化为原生类型）：
  - `concentric` → `insert`（`coaxial="any"`）
  - `coincident` → `mate`（anti_aligned）/ `align`（aligned）
  - `distance` → `mate_offset` / `align_offset`（按法向与 `flip` 定号）
  - `parallel` / `tangent` / `perpendicular` / `lock`（→ `PRO_ASM_FIX`）
- **自动锚点补全与分阶段配合**：从 SW 分析 JSON 转换装配配合时，可直接使用 `crosscad.enrich_mate_anchors_from_inspections(...)` 补全圆柱/平面配合锚点，再由 `crosscad.compile_assembly_mates(...)` 分阶段输出 `component_constraints` 计划。
- **整组替换语义提醒**：`component_constraints` 每次调用会**整体替换**目标组件的约束组，而不是追加；分步加配合时须传入累计约束列表（或使用 `placement="fixed_with_constraints"` / `preserve_fixed_pose=true` 保护已校准的 `transform_13` 位姿不被拉偏）。
