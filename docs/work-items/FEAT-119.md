# FEAT-119：钣金沿草图线折弯与成形状态加料能力

**分类：部分交付，剩余待验收（P08/P09 钣金实机闭环；P10 的钣金局部折弯与成形加料已解除阻断，MCP-P10-01/02/03 均有实机通过的直接能力，P10-04/05/06 维持前批修复）。**（目标版本：0.59.0）

## 钣金能力提升计划（2026-12-05 晚实机更新）

**P08 完整重建与 P09 转接板均已在 Creo 10 实机闭环，同件保存重载成功，体积/表面积偏差均在 0.1% 内。P10 的 v4 "平伸双臂"不是 TXT 几何（TXT 要求 Y=±14.15 折 90°，耳到 Z=26.994）；修复前实机确认 P10 无法用当时的钣金操作按 TXT 建出：① 缺口底边 90° flange 会把相邻底座侧边条整条裁掉并把板边向内拉 2.5 mm；② 20 mm 局部折弯线的 Bend 特征创建后再生失败，只有像 P08 那样在折弯线附近存在大闭合切口时才折叠；③ 回填凸台需要成形状态加料，钣金-实体融合仍被内核拒绝。2026-12-05 晚直接修复后三条均有实测路线：① `auto_relief` 惰性重建成 rip/both，P10 缺口底边包络保持 44.65×41×30；② `sheetmetal_bend.height` 把自由边上的折弯线直接路由为 flange，一次调用得到耳；③ `sheetmetal_attached_wall` 用 selected-body Fill 树把 5.5×6.35×2 凸台并入既有钣金 body（体积 +69.85 mm³、body 数不变）。P10 的实体混合路线仍保留为显式非钣金对照件：体积 3577.31 mm³（TXT 3421.89，+4.54%）、面积 4432.82 mm²（+1.60%）、包围盒 44.65×41.0×29.04 mm、保存重载 true。剩余 P08 4 项偏差（volume +0.024%、area +0.017%、CoG 略偏、平面/圆柱面数 45/34 vs TXT 30/23）源于 Creo 求解器三角切口拟合误差；P09 2 项 −Y R1 round 面积 7.8 vs 理想 9.2 源于 flange+round 拓扑相交。** 指定分支 `codex/bug-240-txt-feedback-fixes` 与本地 `main` 同指 `cca2521f507023d46c22429d044c4a037def4ca8`，版本标识 0.58.0，工作树有未提交改动。**

最终 46 实例装配已在 2026-12-05 重建：模型 `eb4ab15bc66642fe81d2d6434eadff2b`（`txt_stand_asm_v17_a65bfb`，rev 6，46 组件，保存重载 true）；位姿逐行取自 TXT 附录 D，组件全部为本工作区 MCP 建出的零件，未导入外部 CAD 文件。包络（零件包围盒并集口径）227.885×151.000×100.000 vs TXT 227.883×151.000×100.005；体积 128650.81 mm³（+0.92%）、表面积 166449.53 mm²（+1.04%）、体积加权重心 (−78.612, 0.321, 42.013) vs TXT (−78.313, 0.019, 42.309)，重心在 ±0.5 mm 内。体积残差主要来自 2026-12-04 遗留件 P01/P02（折线端盖、未做 R1.5）与 P04/P11/P12/P13/P15 的简化倒角，明细见 2026-12-05 验证报告 第 6 节。

### P08 同件建模记录（精度差异见下方专项回归）

| 复核项 | 2026-12-04 Creo 10 保存件的证据 |
| --- | --- |
| 双耳、双唇边、三类孔槽在同一零件 | 从毛坯到最后一道横孔共 21 个作业，原始作业的模型 ID 相同，每步均保存重载成功。先划分两片耳的区域，各做一道直线折弯。用 44.81 mm 宽毛坯并修齐圆头两侧余料，在 X=±22.405 mm 挂折边，得到两侧外缘 X=±24.405 mm。这条外折等效路线已在该样件通过。 |
| 双耳共用一根销轴的位置 | 最终模型有一个材料体。两片耳各有两片 R4 半圆柱孔壁，轴线均过 X=0、Z=−16 mm 并平行 Y；两段孔壁各跨板厚 2 mm，分别位于 Y=[−50.139,−48.139] 和 [48.139,50.139] mm。相邻作业体积差给出外端孔、腰形槽和双耳横孔去料量 100.5331、232.5310、201.0619 mm³。 |
| 整件外形 | 折后 X=[−24.4050,+24.4050]、Y=[−75.49985,+75.49985]、Z=[−25.25781,0] mm，六个极值与 TXT 的最大偏差 0.000194 mm 以内。体积 13727.464 mm³（+0.024%），表面积 15295.402 mm²（+0.017%）。前一次失败件也保留作反例：其 X 仅达 ±22.405 mm，体积比 TXT 小 7.15%。 |
| 折弯位置与端部让空 | P08 双耳均使用 `bend_location="two"`、`y_factor=π/4`。另件验证了 `bend_location="both"` 及 `sheetmetal_bend` 的撕裂、拉伸、长圆端部让空；三种让空的特征树两端回读类型分别为 1、2、4，并均保存重载成功。矩形让空及直线 L 截面折边已有独立样件。 |

### 接下来的顺序

| 顺序 | 先离线做什么 | 后续实机如何验收 |
| --- | --- | --- |
| 1 · P08 精确几何与公开说明 | 同件和窄件两份回放已完成，驱动已补齐孔壁、材料体、六向极值及原生表面积等检查。后续同步公开参数说明并定位剩余几何偏差。 | 用更正输入验证 Creo 10/12.4，再做公开 MCP 黑盒；按专项表逐项对照 L3。 |
| 2 · P09 法兰尺寸与四角 R1 | Creo 10 已完成同件建模，体积 3042.46 mm³（TXT 3043.65、**0.04%**），表面积 3681.37 mm²（TXT 3683.59、**0.06%**）。Flange 附着 Y=−19.6 内缘、flip=true 材料入、总深精确 −6.35 mm。四角 R1 均已创建，−Y 两凸台因法兰拓扑面积比理想四分圆柱略小。 | 驱动见 [P09 adapter](../../tools/live_tests/test_feat119_p09_adapter.py)，报告在 `build/feat119_p09_adapter/20261205T094706_6ab4f8/`。四角 R1 用量具 `p09_checks` 再核；源件体积差 1.19 mm³ 来自切口深度 4.25 vs TXT 标注。 |
| 3 · P10 双耳与销孔（**2026-12-05 晚：钣金路线已解除阻断，直接修复见下节；实体混合件保留为对照**） | v4 的平伸双臂与 TXT 不符（TXT：Y=±14.15 折 90°、耳到 Z=26.994、体积 3421.89）。修复前探针确认：`sheetmetal_flange` 90° 于缺口底边会裁掉相邻侧边条并把板边从 Y=14.15 拉到 Y=11.65；`sheetmetal_bend` 的 20 mm 局部折弯线创建后再生失败（加 R1.6 端部圆孔无效）；P08 完整顺序可成功，仅保留月牙切口也可成功，说明局部 Bend 依赖折弯线附近的大闭合切口。P10 因此改为 `test_feat119_p10_solid.py`：底座闭合轮廓拉伸 → YZ 四分之一圆环（R0.5/R2.5）拉伸 → XZ 耳板（20→12.544、R6.35 头）拉伸 → 回填凸台 → 12 条 R1 → Ø25/2×Ø5/Ø6.5。box 44.65×41.0×29.04，vol 3577.31（+4.54%），area 4432.82（+1.60%），saved=true（`build/feat119_p10_solid/20261205T131759_af92b8f9/report.json`）。 | 2026-12-05 晚已用 `auto_relief`、`sheetmetal_bend.height`、`sheetmetal_attached_wall` 分别打通三项；P10 完整钣金件仍需解决 v5 下游切除/草图求解失败后整件验收。实体混合件继续作为显式非钣金对照。P10 的 TXT `臂根 R0.5 让位` 已按允许近似简化为直角。 |
| 4 · 角部、复杂截面与一体成形 | [FEAT-014](FEAT-014.md) 从已有四类端部让空出发，补角部让空、斜接组合和实际去料。按 [DEV-078](DEV-078.md) 为圆弧折边、卷边、台阶折边建立截面与展开长度对照；为百叶或压凸选一个有工具曲面或冲头的最小样件。 | 分别量角隙、缺口、圆弧半径和切点，以及展开长宽和折回尺寸。成形件要有单一材料钣金体、实际成形高度、局部板厚和相应展平行为。普通实体合并入钣金主体的限制继续适用；矩形平面补片/凸台可走 `sheetmetal_attached_wall`（2026-12-05 实机）。 |

同分支可复用 [BUG-240](BUG-240.md) 的朝材料切除与双向切除、[BUG-241](BUG-241.md) 的三点弧与共圆校正、[FEAT-120](FEAT-120.md) 的装配实例包络与圆柱轴测量。长计划仍按已保存的小作业串联；[FEAT-121](FEAT-121.md) 已实现中途 `save` 的明确拒绝，作业内局部提交仍待设计。

### 2026-12-05 MCP-P10-01…06 修复批次（实机）

针对 2026-12-05 验证报告 的问题清单，本轮只实现可实测的准入、回执与几何能力；未伪造内核能力。驱动 [test_p10_feedback_fixes.py](../../tools/test_p10_feedback_fixes.py)，报告 `build/p10_feedback_fixes/20261205T153257_244bb43e/report.json`，35/35 检查通过（含正/负/对称/非对称/通孔深度区间、多边形原点、polygon resize 拒绝、flange/bend 失败回滚）；单测 [test_mcp_p10_feedback_fixes.py](../../tests/unit/test_mcp_p10_feedback_fixes.py) 17 项通过，全量单测 5087 项通过（`tools/test_unit.py`，550.1 s），Ruff 通过。

| 条目 | 修复 | 实机证据 |
| --- | --- | --- |
| MCP-P10-01 | （已被 2026-12-05 晚直接修复取代，见下节）`sheetmetal_flange` 在创建前后测量材料包络；任一轴收缩超过 `radius + SMT_THICKNESS + 0.05` 时，`aliases.<label>.adjacent_material` 报 `status="detected"`、具体轴与移出跨度，并给出 `sheetmetal_split_area`/局部折弯建议。新增 `reject_adjacent_material_loss=true` 可在检出时失败并由作业回滚。薄板厚度优先读 `ProSmtBodyThicknessValueGet`，该 SDK 无此 API 时回退 `SMT_THICKNESS` 参数。 | P10 缺口底边 flange：`status=detected`，Y 从 `[-20.5, 20.5]` 收到 `[-20.5, 14.15]`，`removed_span_mm=6.350000`，`threshold_mm=2.55`（R0.5+t2.0+0.05）；拒绝模式下作业失败、消息含回滚说明、模型 revision 未变。P08 两处 lip 与 P09 flange 均为 `status=none`，自由边无误报。 |
| MCP-P10-02 | （已被 2026-12-05 晚直接修复取代，见下节）`sheetmetal_bend` 不再让共享健康检查只报 `unregenerated`：创建后立即读特征状态，失败时抛错并带 `operations[i].bend_failure`（失败阶段、特征状态、折弯线曲线数、角度/半径、折弯前三轴包络与可操作建议）。 | 20 mm 局部折弯线：`feature_status=6 (unregenerated)`，消息明确要求折弯线两端贯穿让位/闭合切口、`sheetmetal_split_area` 或改用自由边 flange。 |
| MCP-P10-04 | `sheetmetal_planar_wall` 新增 `profile: [[u,v],…]`（3…200 点、自动闭合、不接受重复末点），与 `length/width` 互斥；原生用闭合多段线建第一壁，按鞋带公式面积 × 厚度验证体积、按 profile 范围验证 u/v/n 包络。回执新增 `form="polygon"`、`profile_area_mm2`、`profile_points`；多边形壁不支持矩形 resize。客户端还会用回显的 `profile_points` 复算面积与 u/v 边界，防止面积和体积用同一个错误数字互相背书。 | P10 底座 8 点轮廓（44.65×41 减 20×6.35 缺口）一次建成：`form=polygon`，`profile_area_mm2=1703.65`，体积 3407.300 mm³，包络 44.65×41.0×2.0；`origin=[-5,-5]` 的 10×10 profile 实测包络 u/v `[-5,5]`；对 polygon 壁提交矩形 resize 被原生拒绝并给出可操作消息。本轮未做保存重载。 |
| MCP-P10-05 | `extrude_depth` 新增 `depth_span_mm`，始终给出沿草图法向的实际区间并注明 `depth_meaning`；通孔标 `source="not_applicable"`、`depth_meaning="not_applicable"`。 | 实测：`both_sides=true, depth=4` → `[-2,2]`；负向盲切 depth=1 → `[-1,0]`；正向非对称 depth=1/depth2=0.5 → `[-0.5,1]`；正向盲切 depth=2 → `[0,2]`；通孔 → `not_applicable`。P10 报告的 `depth=20` 由同一字段给出 `[-10,10]`。 |
| MCP-P10-06 | 圆角/倒角在 after 体积探针前强制 `ProSolidRegenerate(..., PRO_REGEN_FORCE_REGEN)`；若仍出现“圆角面已建但体积不变”，回执改标 `material_measurement.status="unreliable"` 并撤回 `material_delta_mm3`，不再把陈旧读数当“中性”。 | 40×40×10 实体一条 10 mm 竖边 R1：`material_delta_mm3=-2.146049`，理想 `-(1-π/4)×1²×10=-2.146018`，差 3.1e-5 mm³。 |
| MCP-P10-03 | （已被 2026-12-05 晚直接修复取代，见下节）保持 `SHEETMETAL_SOLID_ADD_UNSUPPORTED` 硬阻断；指引补充 Creo 10 `ProFeatureWithoptionsCreate=-1`、`ProSmtedgeContourGet=-8`、`new_body=true` 只得第二材料体，以及“实体混合件为显式非钣金降级路线”的标注要求。`ProSmtAddWall`/成形状态加料仍待评估。 | 离线单测校验阻断消息包含 `new_body=true`、`Creo 10` 与 `non-sheetmetal`；本轮未把实体凸台并入钣金体。 |

回归：P08 整件体积 13727.464 mm³（+0.024%）、面积 15295.402 mm²（+0.017%），与 2026-12-05 基线逐位一致；P09 体积 3042.464 mm³、面积 3681.367 mm²，也逐位一致。两者原有 4/2 项 TXT 偏差检查仍按报告记录失败（非本轮回归）。P10 v5 两 flange 体积 3799.459 / 4900.772 mm³ 与基线一致。未测：Creo 12.4 上的 flange/round 新回执、多边形壁的孔/多环与保存重载、多材料体、成形状态加料。

#### 2026-12-05 晚直接修复批次（P10-01/02/03 实机）

用户要求对 P10-01/02/03 直接修复，不再只做检测或报错。三项均以新原生能力落地，并通过同一 P10 形状实机验证；旧的两项能力保留在历史表中，行为由本批次扩展：

| 条目 | 直接能力 | 实机证据（Creo 10.0.0.0，release 42） |
| --- | --- | --- |
| P10-01 | `sheetmetal_flange.auto_relief`（默认 true）：先按旧的无释放树创建；仅当创建后测量到相邻材料确实被裁掉时，删除该特征并用 `{type:"rip",ends:"both"}` 重建一次。显式 `relief` 或 `auto_relief=false` 跳过探测与重建；`adjacent_material` 回执继续保留。 | 同一 P10 缺口底边：默认 `auto_relief={type:rip,ends:both}`、`adjacent_material.status="none"`、包络 44.6500015×41×30；同件 `auto_relief=false` 仍复现 `status="detected"`、Y 缩 6.35。P08 两 lip 不触发重试，体积 13727.46369611348 mm³、面积 15295.402261677678 mm² 与修复前基线逐位一致。 |
| P10-02 | `sheetmetal_bend.height`：折弯线恰为一条直线曲线、其两端无向唯一匹配一条当前自由边时，不再创建 Bend，而是在该边上直接生成同角度/同半径的 flange（`operations[0].route="flange_on_free_edge"`）；`fallback_flip` 控制截面伸展方向，`fallback_tolerance_mm` 控制端点匹配容差。 | 同一 20 mm 缺口底线：`height=30, 90°, R0.5` 一次调用成功，route 为 `flange_on_free_edge`、alias 记录为 `sheetmetal_flange`、`adjacent_material.status="none"`、包络 44.65×41×30，保存重载 true。不设 height 时仍保留原 Bend 失败诊断、可操作消息与回滚。 |
| P10-03 | 新操作 `sheetmetal_attached_wall` 与工具 `creo_sheetmetal_attached_wall`：Fill 树改用 `PRO_E_BODY_USE=PRO_BODY_USE_SELECTED` + `PRO_E_BODY_SELECT`，把矩形平面墙的材料并入既有钣金 body；墙沿用零件板厚（`thickness` 必须等于实测板厚，原生不写 `SMT_THICKNESS`）；可显式 `body_id`，省略时要求恰有一个有材料的钣金 body。 | P10 5.5×6.35×2 凸台一次调用：`volume_added_mm3=69.85000000000082`、`volume_status="verified"`、`body_count 1→1`、`material_bodies=1`、保存重载 true；包络 Z 从 −2..0 增至 −2..2。 |

驱动与检查：
- 专项探针 [probe_p10_direct_fixes.py](../../tools/probe_p10_direct_fixes.py)：13/13 通过，报告 `build/p10_direct_fixes/20261205T085802_b54b61/report.json`。
- P10 反馈驱动 [test_p10_feedback_fixes.py](../../tools/test_p10_feedback_fixes.py)：51/51 通过，报告 `build/p10_feedback_fixes/20261205T170009_38e0205e/report.json`；覆盖 P10-01 默认/`auto_relief=false`/拒绝回滚、P10-02 原失败诊断与 height 路线、P10-03 体积与同 body，以及各成功作业 `saved_file_reloaded_and_verified=true`。
- 单测 [test_mcp_p10_feedback_fixes.py](../../tests/unit/test_mcp_p10_feedback_fixes.py) 新增 auto_relief、bend.height、attached_wall、body_id 与驱动草图名保护用例；全量 `tools/test_unit.py` 5101 项、0 失败、6 跳过（跳过均为符号链接权限、固定 MSVC 路径或归档缺失，非本轮），报告 `build/unit_test_report.json`；改动 Python 文件的 Ruff check 与 format 通过。
- 回归：P08 体积/面积与修复前基线逐位一致（13727.46369611348 mm³ / 15295.402261677678 mm²，`build/feat119_p08_full/20261205T170323_bbb395d7/report.json`），仍为 4 项已知 TXT 偏差（volume +0.02378%、area +0.01702%、CoG、面数 45/34 vs 30/23）；P09 体积 3042.4643664663504 mm³、面积 3681.3670177298436 mm²，与基线逐位一致（`build/feat119_p09_adapter/20261205T170733_5a2b63/report.json`），仍为 2 项已知 −Y R1 面积偏差。P10 v5 以显式 `auto_relief=false` 保持旧 TXT 形状，两 flange 体积 3799.459301 / 4900.772134 mm³ 与 14:14 基线一致；其后续 `trim_bottom_ear`、`lug_profile`、`pin_hole` 等失败是既有切除方向/草图求解问题（报告 `build/feat119_p10_v5/20261205T170832_fa260537/report.json`），不是本轮 flange 回归。
- 未测：Creo 12.4 上的三项新路径；`sheetmetal_attached_wall` 的显式多 body 选择（本轮只验证默认唯一 body）、非矩形 profile、与折弯/展平/去材料的交互；`auto_relief` 在更多部分边形状上的触发边界；P10 的 12 个 R1 与完整钣金件仍待下游切除问题解决后整件验收。

证据环境（本批次）：Windows x64，Python 3.12.10（`.venv`，驱动与 `tools/test_unit.py`），Creo 10.0.0.0（release 42）；HEAD `cca2521f507023d46c22429d044c4a037def4ca8`（工作树有未提交改动，94 项）；worker SHA256 `9a7955da9304cdd0a20408921b5b17a1cafb95bc795f7b0ce534a1d663cbb5ed`；受测 `native/*.cpp` 合计 SHA256 `0bf727c1cd7f88dbb82f9bf00081b0263ccf028a30e52c485cd09482d3004955`；`build/source.sha256` 为 `a3b2a5beffefe3a4029979aaec3fc00c3a519a7a98e37859d402307f88587403`。

证据环境：Windows x64 / Python 3.13.14，Creo 10.0.0.0（release 42）；HEAD `cca2521f507023d46c22429d044c4a037def4ca8`（工作树有未提交改动）；worker SHA256 `06cff648be2b10be3359544602e597791c9f1771a8ad5a66f5b3c660a045f8a7`；受测 `native/*.cpp` 合计 SHA256 `7080467f19231cc1285678c1670ffcdfcdabb19a56fca82f70599a485a768f03`；驱动 `tools/test_p10_feedback_fixes.py`（报告 `build/p10_feedback_fixes/20261205T153257_244bb43e/report.json`）、`tools/live_tests/test_feat119_p08_full.py`（`build/feat119_p08_full/20261205T140920_b6a8fcac/report.json`）、`tools/live_tests/test_feat119_p09_adapter.py`（`build/feat119_p09_adapter/20261205T141325_c2eceb/report.json`）、`tools/live_tests/test_feat119_p10_v5.py --probe`（`build/feat119_p10_v5/20261205T141423_942dde2a/report.json`）。

### 2026-12-05 专项离线回归

判据取自《监视器显示器固定支架_跨软件三维建模自然语言说明_v1.7.txt》P08 精确自检、P09 和附录 A.2/H.2（输入 SHA256 `95a900a2b6f130fb878dddbc167902017f421d9caa668634be45cd0c9b7c1176`）。[只读回放工具](../../tools/monitor_bracket_checks.py) 直接读取原生作业 JSON。[P08 整件](../../tools/live_tests/test_feat119_p08_full.py) 也调用相同断言，[双耳专项](../../tools/live_tests/test_feat119_p08_ear.py) 复用两耳孔壁检查。两个驱动的建模输入均已改为 Z=−18 mm，尚未用该输入重新建模。

| 回放样件 | 实际结果 | 下一步 |
| --- | --- | --- |
| P08 整件 `6183d8623b3344498ebd7be52fc7e97c` | 六向极值在 0.005 mm 内，一个材料体，外端孔和腰形槽孔壁位置通过。两耳孔轴均在 Z=−16 mm，目标 −18 mm。体积 +0.02378%、表面积 +0.01702%，各超出 0.01%；重心 Y/Z 超出 0.001 mm。原生面为 45 平面、34 圆柱、4 其他，对照要求 30、23、4。早先较窄的整件 `d7cdcbfa0f7e42269321457bb530cbc4` 另有 X 两端超差。 | 用更正孔位重建，量两耳孔壁、体积、面积、重心，并追踪拆分面。当前检查核对面类型计数；完整 L3 还须跨 CAD 逐面匹配及棱、顶点对应。 |
| P09 转接板（Creo 10 实机 2026-12-05） | 12 作业，模型 id `p09_68fa96`（rev9）。板 44.5×39.2×2（Z −2..0）、flange Y=−19.6 附着 flip=true 材料入、R0.5、高度 6.35、`y_factor=π/4` 后自由端精确 −6.35 mm、总深 6.35 mm；三缺口 Y −20.6..−17.1 深 4.25；四角 `round size=1`；Ø19.05 与两侧 Ø4.2 均保存重载。最终：体积 3042.46 mm³（TXT 3043.65、**−0.04%**）、表面积 3681.37 mm²（TXT 3683.59、**−0.06%**）；−Y 两凸台 R1 圆柱面存在（半径 1、轴 Z、中心 ±(21.25, 18.6)），但面积 7.799 vs 理想 9.189（因法兰拓扑使 Creo 仅生成约 85% 四分弧）。`p09_checks` 其余检查全部通过。 | 原先“板内加料被 schema+原生双阻断”的问题已由 2026-12-05 晚 `sheetmetal_attached_wall` 解决（见下节）；本行保留 P09 自身的 −Y R1 面积偏差待验收。 |

P09 按 H.2 的固定板四角核对。由 X=±22.25、Y=±19.6 及 R1 得到四条候选竖轴的平面位置 (±21.25, ±18.6) mm。每个角须有相应象限的四分之一圆柱面，落在板体、与板厚区间相交。理想尺寸夹具、反折但总深正确、折向正确但总深不足、圆角出现在错误角位等用例见 [专项单测](../../tests/unit/test_feat119_monitor_brackets.py)。

复核环境为 Windows x64 / Python 3.13.14，HEAD `cca2521f`，工作树有未提交改动。受测源码指纹 `6563588b5d37d7c220db58a8a788edab07d0b4c6362b4d663b145584f218db93`。运行 `python -m unittest tests.unit.test_feat119_monitor_brackets` 共 10 项通过；合并 15 个钣金相关模块共 436 项，435 通过、1 项因固定 MSVC 路径跳过。本轮全程离线。复跑例：`python tools/monitor_bracket_checks.py p09 jobs/7a683e27da26429188c5dfc16ab7243b/native_result.json`；上表三份旧样件均按预期返回 1。逐项实测、预期、输入指纹与命令在 `build/feat119_monitor_bracket_offline/20261205T090357315219/report.json`。

### 前次离线核验（更新断言前）

核对本机 `build/feat119_p08_full/20261204T232715_c3e91c6c/report.json` 与同目录树下 `20261204T232306_fd74f977` 的失败报告，逐个重读成功件的 `job.json` 和 `native_result.json`。终作业 `6183d8623b3344498ebd7be52fc7e97c` 的孔壁面 ID 为 1531、1533、1549、1550。原生结果 SHA256 为 `fb0eee379e0205ae0b37e3f6444af1671571b25824e50301cef334b1d6da2277`。驱动见 [P08 整件](../../tools/live_tests/test_feat119_p08_full.py) 与 [双耳专项](../../tools/live_tests/test_feat119_p08_ear.py)。

2026-12-05 在 Windows x64 / Python 3.13.14 用 `python -m unittest` 重跑名称含 `sheetmetal`、`flange`、`native_planar_wall` 的 15 个模块，426 项中 425 项通过，1 项因测试固定的 MSVC 安装路径而跳过；同一段 C++ 断言用本机 MSVC x64 另编译运行。另跑 BUG-240/241、FEAT-120/121、草图坐标、会话擦除与建模准入 9 个相关模块，111 项通过。当前受测源码指纹（含未跟踪源码）为 `dafb456e36541cd4ce7c43a3b53a02e2cb5dd39b6fea9a18e85239817f94c2c5`。本次复核未连接 Creo。上一轮离线基线保存在 `build/sheetmetal_offline_review_20261204/`。

## 问题与范围

- **来源**：2026-12-04 监视器支架 TXT 建模缺口 5.1、5.2。实建中 P08（立柱支架）的竖耳、折弯让空、过渡段与唇边无法用现有钣金操作表达：没有"绘制的折弯/沿草图线折弯"操作，且普通加料合并进钣金本体被 `SHEETMETAL_SOLID_ADD_UNSUPPORTED` 拒绝（Creo 12.4 实测；Creo 10 探针 2026-12-05 确认 `extrude add plain` 被 schema 阻断、`thin=2.0` 绕过 schema 但 `ProFeatureWithoptionsCreate=-1` 原生拒绝）。
- **范围**：
  1. 核对 SDK 后评估 `ProSmt*` 折弯元素树、折后壁与折弯让空区的原生实现与输入契约。**已完成**（P08/P09 同件建模通过，SDK 查证 + 实机闭环）。
  2. 成形状态下加料的替代路线：`extrude add plain` 被 schema 阻断；`thin=2.0` 过准入但 Creo 10/12.4 均 `ProFeatureWithoptionsCreate=-1` 原生拒绝；`sheetmetal_flange` / `sheetmetal_wall` / `new_body=true` 均不满足 P10 所需的"板内延伸 + 共面凸台"。`sheetmetal_flange angle=0` 仅适用于**整条自由边**的同平面延伸（原生 `advanced.cpp:2652` 注释"angle 0 is a straight in-plane continuation"，schema `Field(gt=0)` → `Field(ge=0)`），不能替代 P10 的局部耳根折弯与回填凸台；90° flange 还会裁掉折弯线同侧的相邻材料（2026-12-05 探针）。实机约束：① attach edge 必须是 plate FREE 外边界；② flanges 必须在 rounds 之前；③ 折弯线只跨部分宽度且两侧仍有同侧材料时，flange 会删除相邻面。P10 因此按 TXT 几何改为实体混合件（见验证报告 MCP-P10-01…03）。
  3. 保持现有 `SHEETMETAL_SOLID_ADD_UNSUPPORTED` 硬阻断与指引不变；实体混合件只作为显式降级路线，交付时须在回执/文档标注非钣金身份，直到替代路线有实测证据。

## 已交付（范围 1：绘制折弯）

1. **新操作 `sheetmetal_bend`**（`native/advanced.cpp`、`schema.SheetmetalBendOp`）：构建 Creo Bend 特征（`PRO_FEAT_BEND`），角度型（`PRO_SMT_BEND_FORM_ANGLE`）、内外角/内外半径、`fixed_side`/`bend_location`/`direction` 三个 `ProBendSide` 枚举、开发长度 Y 因子。输入两条路线互斥：
   - `sketch`（+ 可选 `surface`）：墙体面上的直草图，取其直线曲线作为折弯线；
   - `curves`：显式直线曲线链（`PRO_SMT_BEND_LINE_CURVE`）。
2. **原生折弯线形态的实测定界**：SDK 文档的 `PRO_SMT_BEND_LINE_SKETCH`（`PRO_E_SEC_USE_SKETCH` 引用草图特征）在 Creo 10 四种变体（绿面/白面、草图建在面上/命名平面）全部 `ProFeatureWithoptionsCreate=-1` 且元素错误列表为空；同一折弯线以 `PRO_SMT_BEND_LINE_CURVE` 传入即可正确折弯。因此草图路线改为**读取草图自身的直线曲线**再走曲线形态，并把取到的曲线 id 写进回执（`curves_derived_from_sketch=true`）。草图复合曲线（`PRO_ENT_CMP_CRV`）会使再生失败，故优先使用普通直线曲线。
3. **同一作业限制的显式拒绝**：折弯线草图若在同一作业内新建，Creo 10 会创建 Bend 但再生为 unregenerated（两作业、草图已保存后折弯则正常）。执行器按标签识别同作业草图并在建特征前拒绝，错误消息给出"先提交草图作业，再提交折弯作业"的两步路线。
4. **回执**：`operations[i].bend` 发布折弯线类型、实际曲线、草图/面、角度与半径、三个侧向枚举值，以及"物理侧需读保存后包络判定"的说明（SDK 未定义枚举的物理侧）。
5. **折弯端让空（5.1 的"让空"）**：`sheetmetal_bend` 新增 `relief`，复用 `sheetmetal_flange` 的矩形缺口契约（`type="rectangular"`、`ends=both/side1/side2`、盲深 `width`/`depth` 模型单位）。执行器在创建后从特征树回读 `PRO_E_SMT_BEND_RELIEF`，要求两侧 `type=3`、`depth_type=-4` 且 `width`/`depth` 与请求一致，否则整体回滚。本项记录首版矩形让空，其余已验证类型见第 15 项。
6. **自定义线轮廓折边（5.2 的"自定义轮廓壁"）**：`sheetmetal_flange_profile` 解除 DEV-078 门禁（仅线段截面 2-32 段；弧段在准入时拒绝，因弧/hem/joggle 未实机验证）。该操作走 `PRO_SMT_WALL_TYPE_FLANGE` + `PRO_FLANGE_WALL_TYPE_2D_SWEPT`，截面 +x 为墙面法向、+y 在墙内；创建、保存重载、钣金身份与 `sheetmetal_flat_pattern` 展开均已实测。
7. **折后包围盒断言（5.1 建议的"折后包围盒断言"）**：`sheetmetal_bend` 回执新增 `envelope`：创建前/后各用 inspection 同源的 `solid_bounds::scan_part`（tessellated solid union，chord 0.001 mm）测量材料包络，发布 `before`/`after` 的 `min`/`max`/`size` 与每轴 `growth_mm`；测量失败时显式 `status=unavailable` 及原因/查询码，不伪造。`side_semantics` 同步改为按 `envelope.growth_mm` 判定折向，调用方无需再发起二次 inspection。
8. **P08 毛坯与 R23.06 圆头（缺口文档 7.1 第 1 阶段）**：按原 TXT v1.7 的 41×151×2 板（Z∈[−2,0]）建 `sheetmetal_planar_wall`，再用三点弧 R23.06（端点 ±20.5/±63、弧顶 0/±75.5）切出上下圆头；实机包络保持 `41×151×2`、切除量 586.53 mm³（解析约 583.6 mm³），保存重载 true。
9. **P08 六道切口（缺口文档 7.1 第 2 阶段）**：按 TXT 草图 12/15（2 个月牙）与 13/14/16/17（4 个三角）逐条建 sketch+cut，每道切口单独作业。实机发现并固化了两个输入边界：月牙内弧若用"圆心/半径 + 端点"会因 TXT 三位小数圆整产生约 3.5e-4 mm 端点位移而使轮廓开口，改用三点弧（端点 + R9.26 经点 (0,25.7396)）后闭合；三角切口与月牙切口的共享边由 Creo 求解器拟合，尾点移动约 0.396 mm，按 TXT 允许的 0.1–0.3 mm 让步用 `autodim` + `geometry_tolerance_mm=0.5` 显式接纳。六道切口全部保存重载，切除体积 `889.606 mm³`（名义轮廓解析 `894.530 mm³`，−0.55%），板包络保持 `41×151×2`。随后按 TXT 步骤 9 切上外端 Ø8 与下外端腰形槽：切除量分别为 `100.53096491487122 mm³`（TXT 100.5，解析 `π·16·2=100.53096491487338`）与 `232.53096598338925 mm³`（TXT 232.5，解析 `(8.25·8+π·16)·2=232.53096491487338`），均保存重载；最终平板体积 `10572.801423926592 mm³`。
10. **P08 竖耳折弯的拓扑边界（实机证伪局部折弯）**：在 6 道切口后的原 TXT 板上，用 23.994 mm 局部折弯线（Y=±51.139）提交 `sheetmetal_bend`，`fixed_side` 默认与 `two` 两种都使**整侧连通材料**旋转：默认包络 `Y[−51.568,−23.169]`、`Z[−27.361,123.639]`，`fixed_side=two` 为 `Y[25.740,51.568]`、`Z[−27.361,123.639]`，体积仅 +26.9 mm³。原因：6 道切口都是封闭岛，Creo 的前表面仍是一张跨越 41×151 的面（面积 5452.97 mm²），其 Bend 特征按整张面/整侧旋转，不会像 SolidWorks“绘制的折弯”只作用于折弯线两侧的局部面。该路线不能直接生成 P08 竖耳，已回退试验特征。

11. **常规撕裂 `sheetmetal_rip`（范围 1 的局部折弯前置）**：新增 `SheetmetalRipOp` 与原生 `generic_sheetmetal_rip`，按 `ProSmtRegularRip.h` 元素树构建 `PRO_FEAT_RIP` + `PRO_SMT_RIP_REGULAR`：已保存的草图截面（`PRO_E_STD_SECTION` + `PRO_E_SEC_USE_SKETCH`）、投影法向 `normal_dir=green/white`（`ProSmtCutNormDir`）、投影侧 `projection=one/two`（`ProSmtProjDir`）、材料侧 `material_side=one/two`（`ProSketchRipMatSide`）与单个 `PRO_E_BODY_SELECT`。与折弯同样的“同作业草图未保存即 unregenerated”边界，执行器在建特征前按标签拒绝并给出两步作业路线。实机定界：截面必须两端都落在板边界；内部端点截面（X=40, Y 40..80）创建后再生为 unregenerated；`projection="both"` 同样 unregenerated，故 schema 只接受 one/two。回执明确 `material_removed=false`、回显枚举与 body id。
12. **`sheetmetal_bend` 发布缺口**：FEAT-119 交付折弯时遗漏了 `REGISTERED_OPERATIONS` 登记，`creo_capabilities` 的 operations 与 `creo_check_environment.supported_features` 都不会列出该操作。已补登记 `sheetmetal_bend`、`sheetmetal_rip` 与 `sheetmetal_split_area`，单测锁定。
13. **分割区域 `sheetmetal_split_area`（范围 1 的局部折弯解锁）**：新增 `SheetmetalSplitAreaOp` 与原生 `generic_sheetmetal_split_area`，按 `ProSmtSplitArea.h` 构建 `PRO_FEAT_DEFORM_AREA`（已保存草图截面、`normal_dir=green/white`、`projection=one/two/both`、`material_side=one/two` 与单 body）。Creo 10 实机 120×120×2 壁 → 矩形区域（X 40..80）→ 区域内折弯成功，折叠面全部落在 X 40..80 内（区域边界上的折弯失败，折弯线须严格位于区域内部）。
14. **折弯展开长度 Y 因子与 `bend_location`**：`generic_sheetmetal_bend` 与 `generic_sheetmetal_flange` 补齐强制字段 `PRO_E_SMT_DEV_LEN_Y_FACTOR_TYPE=PRO_FACTOR_Y`，同时 `sheetmetal_bend.bend_location` 扩展支持 `one`/`two`/`both`（`ProBendSide`）。实机对照（60×50×2 壁、Y=25 折弯线、R1、t2）定位了此前 P08 竖耳深度偏差 −28.399 vs −25.258 mm（差 π=3.14 mm）的根因：`bend_location="one"` 将折弯展开区放在固定侧，使整段 25.3994 mm 舌片全部悬在 Z=−3 下方；改用 `bend_location="two"`（折弯区在活动侧）并传入对应 SolidWorks K=0.5 的 `y_factor=π/4≈0.7854` 后，Z min 精确收敛至 `−25.2578 mm`（误差 `0.0002 mm`），体积守恒误差 `< 0.001%`。
15. **折弯端让空扩展（`rip`/`stretch`/`obround`）**：`FlangeRelief` 与 `sheetmetal_bend`/`sheetmetal_flange` 原生树扩展支持 `rip`（`PRO_BEND_RLF_RIP=1`）、`stretch`（`PRO_BEND_RLF_STRETCH=2`）与 `obround`（`PRO_BEND_RLF_OBROUND=4`，盲深 `width`/`depth`），创建后从特征树回读校验；`param`、corner relief 与 edge rip 仍显式拒绝。Creo 10 实机 100×60×2 壁 90°/R1 折弯验证 `obround`（回读 type=4/depth_type=-4/width=2/depth=2）、`rip`（type=1）、`stretch`（type=2）与 `bend_location="both"`（对称折叠 51.429×60×51.429、体积 12000.000017 mm³），均 `saved_file_reloaded_and_verified=true`。
16. **P08 原驱动建模闭环（保存件的 L3 偏差见专项回归）**：
    - 双竖耳与两耳横孔（`tools/live_tests/test_feat119_p08_ear.py`，`passed=true`）：+Y/−Y 各自先建 `sheetmetal_split_area`（X ±11.997、Y ±25.5..±65.0）再切 6 道切口，随后沿 Y=±51.139 以 `bend_location="two"`、`y_factor=π/4` 折弯 90°/R1，实测 Z min `−25.2578 mm`（TXT `−25.258 mm`）、体积 `10905.869 → 10905.875 mm³`（+0.00006%）、折叠面全部留在 ±11.997 条带内；切两耳 Y 向 Ø8 横孔（XZ 平面 center `(0, -16)`、`both_sides=true`）移除 `201.0619 mm³`（解析 `201.0619 mm³`、TXT `201.1 mm³`）。
    - 完整 P08 重建（`tools/live_tests/test_feat119_p08_full.py`，`passed=true`）：按 SolidWorks “折弯在外（Bend Outside）”几何等价路线，将毛坯宽设为 `2×(20.5+1.905)=44.81 mm`，端头 R23.06 切除同时修齐 Y=±63 外的 1.905 mm 边条，再在直边 X=±22.405（Z=−2）挂原生 `sheetmetal_flange(height=6, angle=90, radius=1.905, flip_thickness=true, y_factor=π/4)`，外侧面精确落在 `X=±24.405001 mm`；叠加上外端 Ø8（`100.533 mm³`）、下外端腰形槽（`232.531 mm³`）与两耳横孔（`201.062 mm³`），最终包络 X `[−24.405, +24.405]`、Y `[−75.500, +75.500]`、Z `[−25.258, 0.0]`（三轴偏差均 `< 0.0002 mm`），体积 `13727.464 mm³`（TXT `13724.2`，**+0.024%**），表面积 `15295.402 mm²`（TXT `15292.8`，**+0.017%**），全链路保存重载 `true`。

### 实机证据（Creo 10.0.0.0，release 42，2026-12-04）

- 驱动：`tools/test_feat119_sketched_bend.py`，14 项断言全通过。
- 几何：200×100×1 原生平面壁（sheetmetal 模板）→ 中间 u=100 处 90°、R1 折弯。
- 折后包络 `99.93 × 100 × 102 mm`（Z 由 1 增至 102，X 由 200 缩至 99.93），体积 `20028.5 mm³`（原 20000，+0.14%），`saved_file_reloaded_and_verified=true`，折后仍为钣金面（`sheetmetal_type≥1` 的面 ≥2）。
- P08 毛坯与圆头：`tools/live_tests/test_feat119_p08_ends.py`（`passed=true`，5 项断言），41×151×2 板（origin −20.5/−75.5，thickness 向 −Z）→ 上/下 R23.06 三点弧切除；包络保持 X ±20.5、Y ±75.5、Z[−2,0]，切除量 `586.53 mm³`（解析约 583.6 mm³），`saved_file_reloaded_and_verified=true`。作业 `d005c140…`/`829c09df…`。
- P08 平板阶段：`tools/live_tests/test_feat119_p08_cuts.py`（`passed=true`，13 项断言），毛坯+圆头后依次切 2 月牙 + 4 三角（全部重载 true，体积 `11795.469329884156 → 10905.863354824853 mm³`，切除 `889.6059750593031 mm³` vs 名义 `894.5300277089736 mm³`，−0.55%），再切上外端 Ø8（`100.53096491487122 mm³` vs 解析 `100.53096491487338`）与下外端腰形槽（`232.53096598338925 mm³` vs 解析 `232.53096491487338`），最终 `10572.801423926592 mm³`，包络保持 `41×151×2`。作业 `70184458…`（板）、`9ac090ba…`（圆头）、`a0857c7a…`/`acadb720…`（月牙）、`2e7493d3…`/`1ca93296…`/`1e6afbd4…`/`29412992…`（三角）、`ea0e1ed6…`（Ø8）、`81255c18…`（腰形槽）。
- 回执包络（2026-12-04，作业 `20da42cc…`/`1a1d805b…`/`8951dca1…`）：`bend.envelope.before` min `[0,0,0]`/max `[200,100,1]`，`after` min `[0,0,-101]`/max `[99.92920685,100,1]`，与 job 结束 inspection 的 bounding box 逐轴一致（≤1e-3 mm）；`growth_mm` 为 z.min `-101.0`、z.max `0.0`、x.max `-100.07079315`，证明折弯向下并缩短 X。
- 常规撕裂：`tools/live_tests/test_feat119_sheetmetal_rip.py`（`passed=true`），120×80×2 原生平面壁 → 全宽裂纹截面（X=60, Y 0..80）→ `sheetmetal_rip`。作业 `6855d370…`（壁）、`a1c94392…`（截面草图）、`10231db7…`（撕裂），体积保持 `19200 mm³`、包络 `120×80×2 mm`、`saved_file_reloaded_and_verified=true`，回执 `rip_type=regular`/`normal_dir=green`/`projection=one`/`material_side=one`/`material_removed=false`、body id `-5778`。同一裂纹线上的 90°/R1 折弯作业 `1a6b4cbe…` 再生为 unregenerated（撕裂移除了折弯所需的跨线材料）。内部端点截面探针（X=40, Y 40..80）创建后 unregenerated（status 6），`projection=both` 同样失败。
- 单测：`tests/unit/test_feat119_sheetmetal_bend.py`（12 项）与 `tests/unit/test_feat119_sheetmetal_rip.py`（10 项，含 `sheetmetal_bend`/`sheetmetal_rip` 已发布回归）。
- 折弯端让空：`tools/live_tests/test_feat119_bend_relief.py`（`passed=true`），200×100×1 壁、90°/R1、矩形让空 2×2 on both sides；折后包络 `99.93 × 100 × 102 mm`、体积 `20028.539777 mm³`、`saved_file_reloaded_and_verified=true`；回执两侧 `type=3`、`depth_type=-4`、`width_mm=2`、`depth_mm=2`。作业 `a31785a7…`（壁）、`f19f02fa…`（折弯线）、`340a50c6…`（折弯）。
- 自定义线轮廓折边：`tools/live_tests/test_dev078_flange_profile.py`（`passed=true`），200×100×1 壁、+X 自由边、L 截面（10 mm 外腿 + 10 mm 唇边）、R1；折后包络 `210 × 100 × 11 mm`、体积 `21871.238898 mm³`、`saved_file_reloaded_and_verified=true`、钣金面 ≥3；随后 `sheetmetal_flat_pattern` 成功，展平包络 `218.14 × 100 × 1 mm`、体积 `21814.159265 mm³`、重载 true。作业 `0fdf9660…`（壁）、`d0525ee1…`（折边）、`00562737…`（展平）。
- **P08 竖耳等效路线**：`tools/live_tests/test_feat119_ear_route.py`（`passed=true`），200×100×1 壁 → 两条 4 mm 通槽切出 20×20 竖耳 → 耳根内 1 mm 草图线 → 90°/R1 折弯。折前体积 `19840 mm³`，折后 `19845.708 mm³`（+0.029%）、Z 跨距 `21 mm`（向下折，`fold_side=down`）、`saved_file_reloaded_and_verified=true`、仍为钣金面。作业 `bd244186…`（壁）、`0d0660a4…`（槽）、`aa45870f…`（折弯线）、`a413405d…`（折弯）。这证明“先切让空 → 折后竖耳”的路线可由现有能力组合完成。P08 整件实测见第 16 项。

## 剩余待规划

- 范围 2：成形状态下加料（`SHEETMETAL_SOLID_ADD_UNSUPPORTED` 的替代路线）仍无实测证据，硬阻断保持不变。2026-12-05 P10 探针补记：Creo 10 上 `extrude add` 普通路线被 schema 阻断，`thin=2.0` 过准入但 `ProFeatureWithoptionsCreate=-1`，`boolean_bodies` 返回 `ProSmtedgeContourGet=-8` 且展平失败，`new_body=true` 只得第二个材料体；`ProSmtAddWall`/成形状态加料仍待 SDK 查证与样件。普通 `new_body=true` 实体不会自动转为钣金；单特征镜像钣金特征也被原生拒绝（`mirror could not resolve solid feature ... to a mirrorable quilt or curve`），现有替代配方是整体零件镜像或同计划拉伸镜像，已在错误消息中给出。自定义线轮廓折边已交付，可作为“自由边上的折后壁”；但它不能把实体并入已折弯的钣金主体。实体混合件只能作为显式非钣金降级路线，回执/文档须标注。
- `sheetmetal_planar_wall` 的 `profile` 已支持单环闭合多边形（2026-12-05 实机），但不支持孔、多环、自交轮廓和矩形 resize；P10 的“平板外形一次建出”已闭环（含缺口），孔仍按后续钣金安全切除处理。
- `sheetmetal_flange_profile` 仅验证线段截面（2-32 段）；弧段、hem/joggle、该路径上的 relief/miter 与 corner 组合仍未实测，弧段已在准入拒绝。2026-12-04 弧段探针（切线 line+arc）虽能创建并展平，但名义 10×5 四分之一圆弧得到包络 x=205/z=11，与请求截面不符，因此弧段保持拒绝，不做形状外推。
- 折弯让空：矩形缺口（`rectangular`）、长圆缺口（`obround`）、撕裂（`rip`）与拉伸（`stretch`）均已实机通过；常规撕裂 `sheetmetal_rip` 与分割区域 `sheetmetal_split_area` 已交付；`param` 让空与 corner relief / edge rip 仍未接入。
- 局部折弯与 P08 完整闭环：`sheetmetal_split_area` 已解锁 P08 内部舌片的双竖耳局部折弯，并与毛坯外延 + `sheetmetal_flange(flip_thickness=true)` 组合打通完整 P08 闭环（见第 13–16 项，`tools/live_tests/test_feat119_p08_ear.py` 与 `tools/live_tests/test_feat119_p08_full.py`）；普通撕裂仍要求截面两端到达板边界。
- 多段折弯线：2026-12-04 实机探针（`tools/live_tests/test_feat119_multi_bend_line.py`）在一条草图放两条平行折弯线并提交单个 `sheetmetal_bend`，`two_bend_lines_sketched` 通过，但折弯特征 `ProFeatureWithoptionsCreate=-1` 失败（`execute_sheetmetal_bend`）。当前边界：一个折弯特征一条直线；多条折弯线需拆成多个折弯特征（已在 P08 双竖耳中连续实机验证）。
- Creo 12.4 复测与 WorkBuddy 黑盒验收。

## 验收

- 最小闭环零件（竖耳 + 让空 + 过渡段）以指定切除量与 X/Y/Z 极值验收，`saved_file_reloaded_and_verified=true`；Creo 10 与 12.4 各一次实测；不支持的形态明确返回可执行的替代路线。
