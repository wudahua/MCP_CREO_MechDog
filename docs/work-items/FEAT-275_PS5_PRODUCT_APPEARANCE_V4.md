# FEAT-275：PS5 DualSense 产品级外观建模与工业细节装配（V4）

类型：功能

优先级：P2

状态：已验证（待合入发版）

目标版本：0.141.0（待合入 main 后发布）

来源与关联：承接已归档的 [FEAT-271](FEAT-271_INDUSTRIAL_SURFACE.md)（`v0.140.0` 完成阶段 1–5 与 Benchmark V1–V3.1 闭环）；参考 [PS5 DualSense Benchmark 参考](../../examples/ps5_dualsense/README.md)、[功能能力地图](../CAPABILITY_MATRIX.md) 与 [曲面开发与跨端互操作备忘](../development/SURFACE_INTEROP_PLAYBOOK.md)。

分类依据：V1–V3.1 已证明 MCP 工业曲面链、2.0 mm 抽壳、零硬编码语义引用与 7 项同模型改参可行，但整机仍偏向“单张软曲面大壳 + 开孔”，缺少真实消费电子产品的分块硬特征与立体操作件；A1–A4 实施范围与验收标准已明确，填“待开发”。

## 问题或目标

在 `v0.140.0` 收口的 V1 / V2 / V3 / V3.1 中，为了保证单次 `2.0 mm` 抽壳稳定并规避单点退化极点，主壳体采用了 7 站平行 YZ 截面的单段 Bézier 连续放样与平面圆盖封口，且正面仅保留孔洞与贴顶触摸板，导致渲染观感仍偏“肥皂块”、不够贴近真实 PS5 DualSense 工业产品。

本条目目标是在现有 `v0.140.0` 公开能力基线上，通过 **分块主次形体 + 标志性双色咬合缝 + 立体多件精密装配**，将 PS5 DualSense 综合样件推进至“产品级工业外观”，并把过程中沉淀出的建模技巧与必要小能力回流到 `creo-modeling` 工程配方中。

## 范围与分阶段计划

> 说明：严格遵守 `v0.140.0` 公开能力与 Fail-Closed 边界（不越界调用未开放的独立 `quilt_offset`、非平面 N 边 Fill、Loft `normal`/G2、原生 VSS 或 `surface_round` G2），优先使用分块造型、实体/面组 `chordal`/`conic` 圆角、回转球冠、布尔运算与多零件精密装配达成产品级效果。

### 阶段 A1：重构主体外形骨架（告别“肥皂块”）

- [x] **三体块分构**：拆分为“硬朗前倾中台主体 + 左右独立倾斜握把（沿真实 3D 握把轴线构型，末端改用回转半球/椭球封口 + 圆角过渡，消除平面截断圆盖）+ 饱满虎口/肩部过渡（使用 `surface_round` `chordal`/`conic` 与实体大圆角）”。
- [x] **标志性双色分界与“白翼包黑芯”**：黑色内芯相对白色外翼壳整体内缩 `0.8–1.2 mm`，在握把下缘与中台前缘做出 PS5 经典 U 形黑色下巴与两侧尖角白翼；白壳与黑芯之间保留 `0.5 mm` 真实装配阴影缝，消除单板贴顶的割裂感。
- [x] **阶段出口**：素模双色壳四视图 + 45° 特写目视核验轮廓比例逼真、无截断平底、无后缘悬空，精确干涉 **0 对**。

### 阶段 A2：肩部结构（L1/R1 缓冲键 + L2/R2 弧形扳机 + 顶部接口）

- [x] **肩部开槽与台阶**：在黑色中框与白壳前上方切出左右对称肩键安装槽。
- [x] **L1 / R1 独立零件**：贴合前缘弧线的长条弧面按键，与中框/白壳留出活动缝。
- [x] **L2 / R2 独立弧形扳机**：下弯指托曲面造型并配合深色分色。
- [x] **顶部 USB-C 凹槽**：居中腰形开口（`usbc_cut`）。
- [x] **阶段出口**：前视图、右视图与俯视图清晰可见 L1/R1/L2/R2 层次，精确干涉 **0 对** 且保留可测量活动间隙。

### 阶段 A3：正面操作件与人机细节（23 件完整产品总装）

- [x] **双摇杆组件（独立零件 ×2）**：球冠防尘罩 + 圆柱摇杆柱 + 凹面圆环蘑菇头（360° 回转成型），套入火山口内留 `0.5 mm` 径向间隙。
- [x] **独立动作键 ×4（△○×□ 位置）**：凸出顶面并带微球顶的实体按键，与孔壁留活动间隙。
- [x] **独立十字键（4 枚分体斜顶键）**：4 颗独立向中心微倾的箭头块，替代单一整块十字凸台。
- [x] **功能小键 + 冰蓝光条 + 扬声器微孔阵**：触摸板左右两侧装配 `1.2 mm` 浅青/冰蓝发光条零件；补齐 Create / Options 细长竖条小键、下方居中 PS 键与静音条键、以及居中微孔扬声器点阵（盲孔阵列 `spk_holes`）。
- [x] **阶段出口**：全总装 **23 个独立单实体零件**，Creo `ProFit` 精确干涉 **0 对（`0.0 mm³`）**，按 8 组真实材质分色（哑白外翼、钢琴黑中框、浅灰触摸板、冰蓝光条、深灰肩键、深灰摇杆、浅灰按键、功能小键），导出高清多视角 JPEG 与完整 `.asm` / STEP（`685,000 B`），全部零件与总装满足 `saved_file_reloaded_and_verified=true`。

### 阶段 A4：通用能力补丁与工程配方回流

- [x] **按需沉淀高价值小缺口**：梳理并沉淀消费电子外观件实机约束（`XZ` 草图法向与切除方向、`creo_new_assembly` 异步轮询、`creo_recolor_assembly` 会话级防缓存家族命名、同草图分体键防共顶分支校验、椭球端盖回转平滑接续）。
- [x] **工程配方回流**：在 `src/creo_mechdog/recipes/consumer_electronics_product_assembly.md`（注册于 `index.json`，共 16 篇配方）与 `.agents/skills/creo-modeling/SKILL.md` 新增“消费电子分块壳体 + 多件操作件精密装配”工程配方。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与新增 `tests/unit/test_ps5_v4.py` | 风格 0 告警、23 件全部通过 `validate_operations` 且零硬编码拓扑 ID、配方注册单测通过 |
| 本机 Creo 10 / 匹配 SDK | 按 A1 → A2 → A3 顺序在独立工作树实机建模与装配 | 全 23 件单一有效实体、`ProFit` 精确干涉 0 对（`0.0 mm³`）、全件与总装 `saved_file_reloaded_and_verified=true` |
| 视觉与几何自检 | 导出多视角高清 JPEG 与 `.asm`/STEP | 目视确认具备真实消费电子分块比例与细节层次，STEP `685,000 B` 完整导出 |

## 实现与证据

- **2026-12-31 建卡登记**（基线 `main` / `v0.140.0` `651376c1`）：完成阶段 A1–A4 规划落盘。
- **2026-12-31 阶段 A1–A4 实机闭环**（独立工作树 `D:/my/mcp-worktrees/feat-275-ps5-v4`，分支 `codex/feat-275-ps5-v4`，Creo Parametric `10.0.0.0` / `release_numeric=42`，`resident_panel` 回调 `ready / live_identity_verified`）：
  - **受控代码与配方**：
    - [v4_parts.py](../../examples/ps5_dualsense/v4_parts.py)：23 个独立零件零硬编码 ID 计划生成器（白壳外翼 + 椭球回转端盖 + 双色挖槽 + 火山口与面壳按键孔；黑芯内缩中框 + 椭球回转端盖 + `0.5 mm` 翼下/火山口让位 + USB-C 凹槽 + 扬声器微孔阵；L1/R1 缓冲键、L2/R2 弧形扳机、12° 触摸板、左右 1.2 mm 冰蓝光条、双回转凹顶蘑菇摇杆、4 枚微球顶动作键、4 枚分体斜顶十字键、Create/Options/PS/Mute 小键）。
    - [test_ps5_v4.py](../../tests/unit/test_ps5_v4.py)：23 件离线 Schema 校验、零硬编码拓扑 ID 断言与新配方注册回归测试。
    - [consumer_electronics_product_assembly.md](../../src/creo_mechdog/recipes/consumer_electronics_product_assembly.md)（已注册至 `index.json` 并回流至 `.agents/skills/creo-modeling/SKILL.md`）。
  - **Creo 10 实机 23 件零干涉终态证据**（`build/ps5_v4/v4_final/v4_zero_report.json`）：
    - 白壳外翼 `white_shell`：`model_id=39f2f9c64da141039bebba4ce37b4bbf`（rev=4，单一有效实体，包围盒 `155.93 × 99.49 × 54.80 mm`）。
    - 钢琴黑内芯 `black_core`：`model_id=bc518c6af17a4b14ba517b39bae094ec`（含最终火山口让位作业 `bd06136ad7104a3a873c5647ec50542b`，单一有效实体）。
    - 23 件总装 `ps5_v4_zero_asm`：`model_id=d83450c6462a49729b66cf39be1dd482`，装配作业 `acffcd6c3f584d77a4ca04b4fc0f6a7a`（`saved_file_reloaded_and_verified=true`），8 组材质分色作业 `bf3e0e2f62c8408b97e8a1dd5ce43d5f`。
    - **`ProFit` 精确干涉检查**：作业 `90d4c19b63694748b68746b07f2f4702`，`method="pro_fit_exact"`，**`interference_count=0`**，**`total_interference_volume_mm3=0.0`**。
    - **STEP 与多视角渲染**：STEP 导出作业 `833dc8d5cdc84c7c9662c01cdc3ef89f`（`ps5_v4_zero_asm.stp`，`685,000 B`）；已逐张目视核验 `v4_zero_isometric.jpg` 及 7 视角高清预览。
