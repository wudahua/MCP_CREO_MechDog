# D8 装配配合方向、偏置符号与 FEAT-225 锁死标定真值表（Creo 10.0.0.0）

> [!NOTE]
> **规范唯一事实源已迁移（CR-01）**：跨软件三方配合映射真值表已迁入独立 MIT 契约仓 **[wudahua/CrossCAD-IR](https://github.com/wudahua/CrossCAD-IR)**（[`spec/MATE_MAPPING.md`](https://github.com/wudahua/CrossCAD-IR/blob/main/spec/MATE_MAPPING.md)）。本文件作为 Creo 10.0.0.0 本机实机标定兼容副本保留至 Creo `0.13x`。

- **许可证**：MIT（独立实机标定文档，不含任何第三方专有代码）
- **标定时间**：2026-12-23
- **目标内核**：Creo 10.0.0.0（`MCP_CREO_MechDog`，`codex/crosscad-m4-mates` 分支）
- **标定脚本**：[`tools/crosscad_m4_d8_calibrate.py`](../../tools/crosscad_m4_d8_calibrate.py)
- **原始报告**：`D:\机械三维软件互通项目研究\crosscad_bridge\reports\m4\d8_calibration_report.json`
- **关联规范**：[`MECHDOG_EXCHANGE_PROFILE.md`](MECHDOG_EXCHANGE_PROFILE.md)

---

## 1. 标定模型几何

| 零件名 | 尺寸与关键特征（单位：mm） | 标定用途 |
| --- | --- | --- |
| `d8_base_block` | 长方体 `x ∈ [-40, 40]`，`y ∈ [-30, 30]`，`z ∈ [0, 20]`；通孔 `R=8` 位于 `(20, 0)` 沿 `+Z` 贯通；`TOP` 面 `z=20, n=+Z`；`+X` 面 `x=40, n=+X` | 固定基准件（`placement="fixed"`，原点） |
| `d8_slider_pin` | 主体 `x ∈ [-20, 20]`，`y ∈ [-15, 15]`，`z ∈ [0, 15]`；顶面凸台圆柱 `R=10`（`z ∈ [15, 30]`，轴 `(0,0,+Z)`）；中心通孔 `R=8` 沿 `+Z` 贯通 | 从动件（测试贴合、偏置、同心、平行、相切、垂直、锁死） |

---

## 2. D8 实机真值表（SW 语义 ↔ Creo 原生 `component_constraints`）

| SW `mate_type` | SW `alignment` / `flip` / `value` | Creo 原生 `type` | `assembly_side` / `component_side` | Creo `offset`（mm） | 实机结论与约束说明 |
| --- | --- | --- | --- | --- | --- |
| `coincident` | `anti_aligned`（`n_a · n_b = -1`），`value=0` | `mate` | `yellow` / `yellow`（实体面） | `0.0` | **PASS**（两外法向相对贴合） |
| `coincident` | `aligned`（`n_a · n_b = +1`），`value=0` | `align` | `yellow` / `yellow`（实体面） | `0.0` | **PASS**（两外法向同向齐平） |
| `coincident`（基准面） | `anti_aligned` / `aligned` | `mate` / `align` | 必须显式 `yellow`（`+n`）或 `red`（`-n`） | `0.0` | **PASS**（`red` 翻转基准面朝向法向） |
| `distance` | `anti_aligned`，`flip=false`，`d >= 0` | `mate_offset` | `yellow` / `yellow`（实体面） | `+d`（沿装配面外法向） | **PASS**（`z0 = 20 + 10 = 30.000`） |
| `distance` | `anti_aligned`，`flip=true`，`d >= 0` | `mate_offset` | `yellow` / `yellow`（实体面） | `-d`（沿装配面反法向） | **PASS**（`z0 = 20 - 10 = 10.000`） |
| `distance` | `aligned`，`flip=false` / `true` | `align_offset` | `yellow` / `yellow`（实体面） | `+d` / `-d` | **PASS**（`zTop = 30.000` / `10.000`） |
| `distance`（基准面） | `assembly_side="red"`，`offset=±10` | `align_offset` | `red` / `yellow` | 沿基准面**原始法向**签号 | **PASS**（`red +10 → zTop=+10, nz=-1`；`red -10 → zTop=-10, nz=-1`） |
| `concentric` | `aligned` / `anti_aligned` | `insert` | `yellow` / `yellow`（支持 `coaxial="any"`） | `0.0` | **PASS**（严格同轴；不强行翻转初始轴向，朝向由 `mate`/`align` 决定） |
| `parallel` | `aligned`（`n_a · n_b >= 0`） | `align_offset` | `yellow` / `yellow` | `measured_gap_mm`（由 M3 固定基线计算） | **PASS**（实机从 `12°` 精确收束到 `0°`，`R0=[1,0,0]`） |
| `parallel` | `anti_aligned`（`n_a · n_b < 0`） | `mate_offset` | `yellow` / `yellow` | `measured_gap_mm`（由 M3 固定基线计算） | **PASS**（实机从 `170°` 精确收束到 `180°`，`R0=[-1,0,0]`） |
| `tangent` | 平面–圆柱 | `tangent` | `yellow` / `yellow`（**禁止** `coaxial="any"`） | `0.0` | **PASS**（实机 `T=[50.000, 0, 20.000]`，精确等于 `40 + 10`） |
| `perpendicular` | 平面–平面（`PRO_ASM_LINE_NORMAL`） | `perpendicular` | `yellow` / `yellow` | `0.0` | **受限 PASS**：写入并保存成功；但在 10° 初始偏角下未自动拉回 0°（`nx=0.985`），仅适合基线已正交时保留语义 |
| `angle` | 平面–平面（`PRO_ASM_ALIGN_NODEP_ANGLE`） | `angle` | `yellow` / `yellow`（或对齐基准面侧） | 角度（°） | **PASS（FEAT-262 / v0.128.8 解除拦截）**：改用 `PRO_ASM_ALIGN_NODEP_ANGLE`（type 30），Creo 10 `final_reload` 实测 `30.000°` 误差 `3.55e-15°` |
| `lock` | 刚性锁死 | `lock`（FEAT-225 → `PRO_ASM_FIX`） | 无需参考面 | `0.0` | **PASS**（标注 `semantic_lock_as_fixed`，不能独立解锁） |
| `width` | 对称居中 | 对称 `mate_offset`/`align_offset` 或 `fixed` 回退 | 实体面或无 | 实测半间隙 | 显式标注 `approximated_mate`，禁止静默丢失 |
| `gear` | 传动比运动关系 | 无原生映射 | — | — | **GAP-v1**：保留 `fixed`，显式输出 `GEAR_MATE_GAP_V1` |

> **关键实机结论（`distance` 基准面符号法则）**：无论基准面选择 `yellow` 还是 `red`，Creo `offset` 始终沿**底层基准面原始法向**取值，而 `red` 仅翻转参与贴合/齐平的**朝向法向**。因此 `mate_map.py` 计算偏置符号时必须与 `native/assembly_constraints.cpp` 中 `offset_axis_sign` 保持一致。

> **关键实机结论（`parallel` 实现路线）**：Creo 10 中 `assembly_constraints.py` 拒绝裸语义词 `"parallel"`，且 `PRO_ASM_ALIGN_ANG_OFF`（`angle`）在组合约束回读校验中不通过。经实机补充探针验证，`align_offset` / `mate_offset` 配合 M3 固定基线实测法向间距能够严格锁定两平面平行（角度误差 `<= 0.01°`）并 100% 通过原生回读校验。

---

## 3. Creo 10 实机测量证据

### 3.1 主标定矩阵（19/23 通过，4 项明确暴露原生边界）

| 用例 | 约束配置 | 初始姿态 | 实测 `z0` / `zTop`（mm） | 实测 `(x, y)`（mm） | 实测 `nz` / `nx` | `reloaded` | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `a_mate_solid_yy` | `mate`（`base z=20` vs `slider z=0`） | `z=35` | `20.000` / `35.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `a_align_solid_yy` | `align`（`base z=20` vs `slider z=15`） | `z=35` | `5.000` / `20.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `a_mate_datum_yy` | `mate`（基准 `Z=0`, `yellow`） | `z=35` | `0.000` / `15.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `a_mate_datum_ry` | `mate`（基准 `Z=0`, `red`） | `z=35`, `rx=180°` | `0.000` / `-15.000` | `(0.000, 0.000)` | `-1.000` / `1.000` | `true` | PASS |
| `a_align_datum_yy` | `align`（基准 `Z=0`, `yellow`） | `z=35` | `-15.000` / `0.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_mate_off_pos10` | `mate_offset(+10.0)` | `z=32` | `30.000` / `45.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_mate_off_neg10` | `mate_offset(-10.0)` | `z=12` | `10.000` / `25.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_align_off_pos10` | `align_offset(+10.0)` | `z=15` | `15.000` / `30.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_align_off_neg10` | `align_offset(-10.0)` | `z=-5` | `-5.000` / `10.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_datum_y_align_off_p10` | 基准 `yellow` + `align_offset(+10.0)` | `z=-5` | `-5.000` / `10.000` | `(0.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `b_datum_r_align_off_p10` | 基准 `red` + `align_offset(+10.0)` | `z=10`, `rx=180°` | `25.000` / `10.000` | `(0.000, 0.000)` | `-1.000` / `1.000` | `true` | PASS |
| `b_datum_r_align_off_n10` | 基准 `red` + `align_offset(-10.0)` | `z=-10`, `rx=180°` | `5.000` / `-10.000` | `(0.000, 0.000)` | `-1.000` / `1.000` | `true` | PASS |
| `c_insert_yy` | `insert`（`yellow`/`yellow`） | `(25, 5, 20)` | `20.000` / `35.000` | `(20.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `c_insert_yr` | `insert`（`yellow`/`red`） | `(25, 5, 20)` | `20.000` / `35.000` | `(20.000, 0.000)` | `1.000` / `1.000` | `true` | PASS |
| `c_insert_flipped_yy` | `insert`（`yellow`/`yellow`） | `(25, 5, 35)`, `rx=180°` | `35.000` / `20.000` | `(20.000, 0.000)` | `-1.000` / `1.000` | `true` | PASS |
| `d_perpendicular` | `mate` + `perpendicular` | `rz=10°` | `20.000` / `35.000` | `(0.000, 0.000)` | `1.000` / `0.985` | `true` | PASS（未消除初始 10°） |
| `d_angle_0/180/45` | `mate` + `angle` | `rz=12°/170°/40°` | — | — | — | — | FAIL（回读校验不一致） |
| `d_tangent_plane_cyl`（带 `coaxial="any"`） | `mate` + `tangent` | `(52, 0, 20)` | — | — | — | — | 入口拒绝（`coaxial="any"` 仅限 `insert`） |
| `E_lock_only` | `lock`（三件装配） | `(-18.5, 12.25, 35)` | 漂移 `0.00e+00 mm` | — | — | `true` | PASS |
| `E_fixed_only` | `fixed`（三件装配） | `(-18.5, 12.25, 35)` | 漂移 `0.00e+00 mm` | — | — | `true` | PASS |
| `E_lock_with_mate` | `lock` + `mate`（三件装配） | `(-18.5, 12.25, 35)` | 漂移 `0.00e+00 mm` | — | — | `true` | PASS |

### 3.2 Case D 补充探针实测

| 探针用例 | 约束配置 | 初始姿态 | 实测 `R0`（X 轴列向量） | 实测 `T`（mm） | 结论 |
| --- | --- | --- | --- | --- | --- |
| `tan_single` | `mate` + `tangent`（去掉 `coaxial="any"`，单点柱面选择器） | `[52, 0, 20]`, `rz=0°` | `[1.0, 0.0, 0.0]` | `[50.0, 0.0, 20.0]` | **PASS**（精确等于 `40 + 10`） |
| `par_align_off` | `mate` + `align_offset(0.0)` | `[20, 0, 20]`, `rz=12°` | `[1.0, 0.0, 0.0]` | `[20.0, 0.0, 20.0]` | **PASS**（精确拉平为 0°） |
| `par_mate_off` | `mate` + `mate_offset(10.0)` | `[70, 0, 20]`, `rz=170°` | `[-1.0, 0.0, 0.0]` | `[70.0, 0.0, 20.0]` | **PASS**（精确反向平行 180°） |
| `ang_only_45` | 单独 `angle(45.0)`（无 `mate`） | `[0, 0, 20]`, `rz=40°` | `[1.0, 0.0, 0.0]` | `[20.0, 0.0, 20.0]` | 仅在无 `mate` 校验时通过但未停在 45°；不作为可靠角度约束开放 |
| `ang_0_n_side` | `mate` + `angle(0.0, none/none)` | `[0, 0, 20]`, `rz=12°` | — | — | FAIL（回读校验不一致） |

---

## 4. FEAT-225 `lock` / `fixed` 多组件行为总结

- 在 3 组件装配（`base` / `comp_a` / `comp_b`）中，`lock`、`fixed` 与混合 `lock + mate` 均将 `comp_b` 折算为前导 `PRO_ASM_FIX`（其余配合标为 `PRO_ASM_CONSTR_ATTR_INACTIVE`）。
- 实测保存重载后 `comp_b` 位姿漂移恒为 `0.00e+00 mm`，`saved_file_reloaded_and_verified=true`。
- 语义边界：`lock` 在 Creo 中无法在不重写整个约束组的情况下独立“解锁”，因此 `mate_map.py` 必须显式记录标注 `semantic_lock_as_fixed`。
