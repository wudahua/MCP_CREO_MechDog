# FEAT-102：修剪/合并按点保留区域（keep_near_point）

类型：功能

优先级：P1

分类：**部分交付，剩余待规划**。0.53.0 交付：步骤 1 平面刀具 `keep_near_point`（实机 13/13）、步骤 2 `projection_kept` 验证与回执、步骤 3a 曲面刀具（16/16）与步骤 3b `quilt_merge` 交切 API 准入（15/15，交切结果被 Creo 10 内核阻断时拒绝）；交切结果实机仍开放。

目标版本：0.53.0（步骤 1、2、3a 与 3b API 已交付）；交切结果实机未排期

来源与关联：用户任务 4。关联 [FEAT-039](FEAT-039.md)（`creo_surface_trim` / `creo_quilt_merge` 首版与 `keep_side` 语义）、[FEAT-101](FEAT-101.md)（同一台账口径：分步交付、本机 Creo 10 实机、合入只合并）。主入口：`native/surface_trim.cpp`（`generic_surface_trim`）与 `native/quilt_merge.cpp`（`generic_quilt_merge`）。

分类依据：范围与验收已明确，按用户要求拆为三个可分别交付的步骤（平面单刀切 → 曲面刀具 → 交切合并），每步独立提交与验收单元。

## 问题或目标

- **已证实现象**：`creo_surface_trim` 只能用 `keep_side=one|two` 选侧，而“one/two”的物理方向只能从回执 `kept_side_basis` 反读，调用方拿不到直观的“留哪一片”；选侧标志一旦写反，结果就是留下相反一侧，现有回执无法直接暴露。
- **预期行为**：`creo_surface_trim` 新增 `keep_near_point=[x,y,z]`（mm），与 `keep_side` 二选一；原生按参考点相对刀具面的带符号距离决定保留侧，并在修剪后校验该点的投影仍属于结果面，回执返回保留面积与 `projection_kept`。`creo_quilt_merge` 新增独立的交切模式（`mode="intersect"`），两张面各自指定一个保留点；首版只支持单张曲面、单条交线。

## 范围

三个可分别交付的步骤：

1. **步骤 1+2 · 平面单刀切（本机交付）**：`keep_near_point` 第一版只支持刀具为一张基准面（datum plane）切开一张面组。原生先解析参考点 P，取其投影 Q（参考点在目标面组上的最近点），按 Q 相对刀具面的带符号距离 `dQ` 决定 `keep_side`（`dQ>0` → `one`，`dQ<0` → `two`，符号→side 映射以实机锚定为准）；`|dQ| ≤ 1e-3 mm` 或投影不可用 → 建特征前拒绝“无法判断保留侧”（建特征前拒绝不改模型）。修剪后校验：Q 到保留面组的最近距离 ≤ 容差且 UV 在面内 → `projection_kept=true`；否则判定选侧写反，作业报错并由作业级回滚（reload checkpoint）恢复模型。
2. **步骤 3a · 曲面刀具（单张曲面、单条交线）**：刀具面组只含一张曲面时，用 `ProSurfaceXyzdataEval` 返回的法向求参考点投影 Q 到刀具面的最近点 R，按 `(Q−R)·N` 的符号决定保留侧；符号→side 映射需实机锚定。交线条数不测量，文档明示边界（调用方保证单条交线）。
3. **步骤 3b · 交切合并（API 已交付，结果被内核阻断）**：`QuiltMergeOp` 新增 `mode="join"|"intersect"`（默认 `join`），`mode="intersect"` 时必填 `target_keep_near_point` / `tool_keep_near_point`；`join` 禁止这两个字段。原生按实机实测拒绝：交切树的实测结果无法测量与校验（见下节），先按各自参考点分别 `surface_trim` 再 JOIN 亦被内核拒绝（第二刀的刀具是第一片已被切成半片的面，只沿切线相触，`ProFeatureWithoptionsCreate` 返回 -1）。拒绝回执带两片输入面积与两个参考点的投影，不建特征，作业级回滚；`retrimmed_target_quilt` 回退仍仅 JOIN。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / 原生核心 | `tests/native/test_trim_keep_point_core.cpp` | 符号→side 映射、容差拒绝（`|d|≤tol` 拒绝、`>tol` 接受两侧）、mm→原生换算 |
| Windows / Python | `tests/unit/test_surface_trim_schema.py`、`tests/unit/test_job_projection.py`、`tools/dev_check.py` | `keep_near_point` 与 `keep_side` 二选一；偏置/曲线刀具拒绝；新回执键投影；文档与台账计数全过，无新增诊断 |
| 本机 Creo 10 / 步骤 1+2 正常组 | `tools/live_tests/test_feat102_trim_keep_point.py --live --confirm-session-usable` | 40×20 fill，基准面 x=10 切开，参考点在 x<10 侧 → 保留 200 mm²，参考点在 x>10 侧 → 保留 600 mm²，`projection_kept=true`，`saved_file_reloaded_and_verified=true` |
| 本机 Creo 10 / 步骤 1+2 翻转法向组 | 同上 | 同一参考点，基准面 `flip=true` → 仍保留同一片（面积与几何同正常组），`decided_keep_side` 取反 |
| 本机 Creo 10 / 步骤 1+2 切线附近组 | 同上 | 参考点投影落在切线（x=10）上或 ±0.0005 mm 内 → `isError=true`，“无法判断保留侧”，模型 revision 不变 |
| 本机 Creo 10 / 步骤 3a | `tools/live_tests/test_feat102_trim_keep_point.py --live --confirm-session-usable --step 3a` | 圆柱刀具（`revolve` 360° 曲面，半径 10）切 40×40 fill，圆内参考点 → 314.159 mm²，圆外参考点 → 1285.841 mm²，`projection_kept=true`，保存重载通过；反转母线方向使刀具法向翻转（`point_signed_offset_mm` −5→+5、`decided_keep_side` two→one）而保留区域不变；投影落在切圆上 → 拒绝且模型 revision/part hash 不变 |
| 本机 Creo 10 / 步骤 3b | `tools/live_tests/test_feat102_trim_keep_point.py --live --confirm-session-usable --step 3b` | 两个交叉平片（XY/XZ 各 800 mm²）四种参考点组合：交切模式在建模前拒绝，回执 `intersect_blocked=true`、`intersect_block_reason=kernel_intersect_result_unverifiable`、两片输入面积与两个投影在面上，模型 revision/part hash 不变 |
| WorkBuddy 黑盒 | 另行 | 未测，不在本卡当前验收内 |

原生 Creo 10 样件验收不以“宏执行成功/面积相同”作通过依据，须几何对照；证据标明实际环境。

## 步骤 3b 阻断证据（2026-11-30，Creo 10.0.0.0）

两种实现路径均在实机被内核阻断，已写入原生拒绝原因与回执：

1. **文档交切树**（`PRO_E_SRF_MRG_TYPE = PRO_SRF_MRG_INTSCT`，按 ProMerge.h §(1) 组装）：特征创建成功且 `ProFeatureStatusGet` 为 ACTIVE，但 `ProFeatureGeomitemVisit` 只返回 4 个 `PRO_SURFACE`、0 个 `PRO_QUILT`（强制 `ProSolidRegenerate` 后仍为 -4）；这 4 张特性自有面 `ProContourAreaEval`、回退的 `ProSurfaceAreaEval` 与三角化全部失败，保留区域无法测量，两个参考点投影到结果面集时距离 20 mm 且不在面上——任何回执都会是猜测而非观测。
2. **分别修剪再 JOIN**：单独修剪两片各自成功（`target_by_tool`、`tool_by_target` 各 400 mm²、`projection_kept=true`）；顺序执行时第二刀的刀具是第一次修剪后的半片面，与被切面只沿切线相触，`ProFeatureWithoptionsCreate` 返回 -1。两根刀具均为全片或均为基准面时才可行，而 API 只接受两面组与两个点。

因此交切模式保留 schema/接口形状并明确拒绝，避免返回未经校验的区域。后续可选方向：内核升级后复测文档交切树；或引入面-面交线（曲线刀具）并在实机锚定曲线方向→side 映射后分别修剪。

## 实现与证据

- 分支：`codex/feat-102-trim-keep-point`（基于 `main` `4bc0b098`）。
- 2026-11-30：登记 BACKLOG 与本卡。
- 提交：登记；步骤 1+2 原生（`native/trim_keep_point.h`、`native/surface_trim.cpp`）；Python/schema/驱动；步骤 3a（曲面刀具按最近面定侧、修剪面面积回退）；步骤 3b（交切模式与实测拒绝）。
- 实机证据（本机 Creo 10.0.0.0，`tools/live_tests/test_feat102_trim_keep_point.py --live --confirm-session-usable`，dirty 工作区为上述提交前的驱动修改）：
  - 步骤 1+2：`build/evidence/feat102_1_20261130T165954.json`（13/13；含翻转法向与切线附近拒绝，模型 revision/hash 实测不变）。
  - 步骤 3a：`build/evidence/feat102_3a_20261130T170054.json`（16/16；圆柱刀具 314.159/1285.841 mm²，法向翻转锚定）。
  - 步骤 3b：`build/evidence/feat102_3b_20261130T170219.json`（15/15；四组合均按实测原因拒绝，模型不变）。
- 单元测试：`.venv\Scripts\python.exe -m unittest discover -s tests\unit -t .` → 4636 tests OK（skipped=6）；原生核心 `tools/live_tests/test_trim_keep_point.py` → `"success": true`。
- 未测范围：WorkBuddy 黑盒验收；非平面刀具的交切；多张曲面刀具与多条交线；内核升级后的交切树复测。
