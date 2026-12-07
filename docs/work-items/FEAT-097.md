# FEAT-097：按两侧邻面取交线选边

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：0.52.0

分类：**已有修复但待验收**。0.52.0 交付 `geometry_selector` 按两侧邻面取交线（`on_faces` + `length_range_mm` + `expected_count`，`f0c3b610`）与拒绝文案修正（`0d3ca7b3`）；Creo 10 实机 4/4 + 3/3 + 12/12 通过。 发布记录

来源与关联：本轮报告（需从复杂模型可靠找到目标交线再圆角；`inspect_model(near=…)` 的曲面距离算到包围盒，无法证明四张面都经过查询点，返回的 30.2 mm 不足以证明模型上没有更近交线）。原生巡检已读取每条边的 `adjacent_surfaces`。关联 [FEAT-085](FEAT-085.md)、[FEAT-076](FEAT-076.md)、[FEAT-068](FEAT-068.md)。

## 问题或目标

现有 `geometry_selector` 支持特征标签、单面过滤和圆边半径，但缺少“由两张指定面唯一确定其共享交线”的选择能力，无法从复杂模型中可靠定位目标交线。

## 范围

- 在现有 `geometry_selector` 上增加：按两侧邻面取交线、按长度范围筛选、声明预期命中数。
- 查询先返回候选边、长度、邻面和所属实体；`round` / `chamfer` 用同一规则在当前模型版本重新解析。
- 候选数量超出预期时给出候选并拒绝建模；两张面只覆盖一段时回执列明这一段。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与选边契约回归 | 无新增问题 |
| 本机 Creo 10 / 匹配 SDK | 唯一交线、一对面共享多段、跨缝多对面、同半径不同圆、模型改型后旧边失效 | 选中边、预期段数、实际圆角半径、特征状态及重载结果分别记录；候选数超出预期时给出候选并拒绝建模 |

## 实现与证据

- 2026-11-30（未提交）：`src/creo_mechdog/geometry_selectors.py` 新增 edge selector 的 `on_faces:[{kind:'surface',id:N},{kind:'surface',id:N}]`（按两侧邻面取交线）、`length_range_mm:[min,max]` 与 `expected_count`（默认 1）；`on_faces` 与几何锚/单面过滤互斥，`length_range_mm`/`expected_count` 仅伴随 `on_faces`。
- `native/geometry_selectors.cpp` 新增 `selector_edge_on_faces`、`selector_edge_length` 与 `match_geometry_edge_selector` 的 `on_faces` 分支：匹配同时邻接两面的边，长度按直线段/圆弧实测，`length_range_mm` 过滤，命中数等于 `expected_count`（默认 1）且唯一时选中，否则拒绝并在诊断列出候选边 id/长度/邻面。
- 2026-11-30（未提交）：修正 `expected_count` 拒绝文案——命中数恰等于声明的 `expected_count`（>1）时旧文案误写“两面共享边比预期多或少”；现区分“恰好等于声明值，但一条 edge reference 只解析一条边，需按 id 逐条列出或收窄 `length_range_mm`”，并同步 `geometry_selectors.DESCRIPTION` 说明该字段是声明而非多选。`bridge.py build` 编译通过，实机 job `7bf4b225…` 复验。
- 单测：`tests/unit/test_geometry_selectors.py` 新增 3 例（on_faces 锚、形状/范围校验、长度/预期数要求 on_faces），专项 34/34 通过；`bridge.py build` 编译通过；Ruff check/format 通过。
- 实机（2026-11-30，Creo 10.0.0.0）：`tools/live_tests/test_feat097_on_faces.py --live` 4/4 通过——base 块 30×20×10 识别顶面/前面；`unique_intersection` 用 `on_faces` 选中唯一交线 round 成功（体积 6000→5974.2477 mm³，保存重载通过）；`length_filter`（`length_range_mm=[0,5]` 排除 30 mm 边）与 `stale_faces`（面 id 999999 无共享边）均 failed 且体积不变。报告 `build/feat097_on_faces/20261130T091125_13020984/report.json`，SHA256 `fef3f884…`。
- 实机（2026-11-30，相交曲面样件补跑）：`tools/live_tests/test_feat097_intersection.py --live` 3/3 通过——30×20×10 块加 Ø10 通孔，实测体积 `5214.6018366 mm³` 与解析值一致，顶面/底面/孔壁 id 58/53/102 由法向与半径读出；`on_faces:[顶面,孔壁]`（job `bbc5ea70…`）与另一新件的 `on_faces:[底面,孔壁]`（job `277da27e…`）均唯一命中通孔圆边并 round 成功，体积降至 `5185.224693622231` / `5185.224693622513 mm³`，revision 1→2，`saved_file_reloaded_and_verified=true`。报告 `build/feat097_intersection/20261130T105109_e835560c/report.json`，SHA256 `02e73d30…`。
- 同一补跑修正测试脚本读取形态：带通孔 job 清单超过 32 KiB 全额预算时 `creo_get_job detail="full"` 返回分页视图、顶层无 `result`，脚本曾误判“未保存重载”并跳过交线用例（失败证据 `build/feat097_intersection/20261130T104910_849dc3a9/report.json`，其中 job `3171b353…` 实为 saved/reload=true）。现仅在分页时补读 `detail="compact"` 的结局证据，产品代码与默认返回未改。
- 实机（2026-11-30，四场景补跑）：新增 `tools/live_tests/test_feat097_selector_scenarios.py --live`，12/12 通过——①缺口块 30×20×10（顶-前切 4×8×5 缺口，体积 5840 mm³）：顶面 58 与前面 63 共享边 134/135（10/16 mm），默认与 `expected_count=2` 均拒绝（job `0f0b0ed3…`/`7bf4b225…`，体积不变），`length_range_mm=[12,20]` 唯一命中 135 并 round 成功（job `1fd36b4c…`，体积 5840→5826.2654578209，revision 1→2，保存重载），未选的 10 mm 边 134 仍在；②通孔孔壁被缝分成 102/103 两半，顶面 58 分别与两壁命中圆边 112/113（各 180°，合计一整圆），两例 round 成功（job `2fd5cea1…`/`17f21d9d…`，体积 5214.6018→5185.2246936，保存重载）；③60×20×10 两个 Ø10 同半径孔：孔 A 圆边 135/136、孔 B 137/138，分别用各自孔壁命中 135/137 圆角成功（job `5e6b087d…`/`224127c8…`，体积 10429.2037→10399.8265，保存重载），圆角后另一孔圆边仍在；④Ø10 改 Ø16 后旧孔壁 102 与旧圆边 112 消失、无半径 5 圆边（体积 3989.3807，revision 2），旧面组 [58,102] 0 候选被拒绝且体积不变（job `20bf4257…`），改型后按新 ids 读取的 pair 命中新圆边 158 并 round 成功（job `5b148c7d…`，体积→3943.8229618，revision 3，保存重载）。报告 `build/feat097_selector_scenarios/20261130T111829_7db389f1/report.json`，SHA256 `696334d9…`。
- 未验：Creo 9/12.4、WorkBuddy 黑盒；同一 round 一次选择多段（当前需多条 reference 或长度筛选）。

## 2026-12-01：样条近点改动后的回归

Windows / Creo 10.0.0.0 / release 42，基线 `3175b996`、`dirty=true`、worker 源码 `366647e812fc19acc4525c75022ecfc5a4900abd558bae581c438d50574b7966`。通过 `tools/guarded_live_run.py` 执行 `tools/live_tests/test_feat097_selector_scenarios.py --live --confirm-session-usable`，四组共 12 项全部通过。报告 `build/feat097_selector_scenarios/20261201T105151_ee28b20d/report.json`。未覆盖原始 R177.8 交线和 Creo 9。
