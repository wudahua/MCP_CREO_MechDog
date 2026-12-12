---
name: creo-modeling
description: 调用 MCP_CREO_MechDog 工具在 Creo 中建模、改模、装配或按规格书复建零件时的调用端手册：主流程、决策表与踩坑经验。用于“用 MCP 画零件/做装配/按说明书建模”。不用于修改 MCP 源码或 Toolkit 原生代码（那用 creo-mechdog-dev）。
---

# Creo 调用端建模

面向**调用方**：只通过 MCP 工具建模，不读、不改 MCP 源码。基线版本 **0.69.0**；版本不同时先 `creo_server_info` 核对，参数以工具 schema、`creo_capabilities` 与 `creo_get_recipe` 为准，本 skill 只给决策顺序与经验。

## 先分模式

- **探路**（验证 MCP 能力、摸新特征）：允许失败，但产出必须是经验条目（回写 [lessons](references/lessons.md)）和问题清单。
- **生产**（按规格书出零件）：直接消费本 skill；遇到未覆盖的情况，先切回探路，单独做小样，别在生产模型上试错。

## 主流程

1. **锚点表前置**：动手前把每个零件、每道工序的目标列成表——该工序 ΔV、累计体积、面积、质心、包络——并标明每个数是**实测值**还是**估算值**。估算值不能当验收值（规格书里“按平均料厚估算”的数可能差 30%）。
2. **几何机读化（按复杂度选路）**：简单规则轮廓（如 < 8–10 段、无多段圆弧换算）**直接写 JSON 提交**，不要强行写脚本。仅当来自 TXT/点表、单草图 ≥ 8–10 段、或含多段需由圆心+半径换算圆弧时，才写轻量幂等脚本：弧一律写成**三点弧并取劣弧**（不信文字里的“顺/逆”），本地自检打印 `max_gap` 与实体数，保持脚本极简、不过度封装。
3. **查配方**：`creo_get_recipe()` 列主题，相关的读全文。
4. **合并提交**：每次提交都有固定的保存→重载→检查开销（约 40–90 s）。同一零件的低风险特征尽量放进一个 `creo_execute_plan`；对称特征在同一 plan 里用镜像展开（见 [cut](references/cut.md)）。
5. **高风险操作先预演**：圆角/倒角先 `dry_run=true`，看完诊断再提交（见 [round](references/round.md)）。
6. **轮询与读结果**：用 `detail="poll"` 加 `wait_seconds` 轮询；要看单个 op 的细节用 `sections` 过滤（见 [job_results](references/job_results.md)），不要为读结果写一次性解析脚本。
7. **逐工序验收**：每个 op 的 `material_delta_mm3` 对锚点表打勾；最后核对体积、面积、质心与 `saved_file_reloaded_and_verified=true`。
8. **收尾回写**：按下文规则追加经验条目。

## 红线

- **同一假设失败 2 次必须换策略**：停下来读诊断字段、跑 `dry_run`、查 references，不要微调参数再交第 3 次。
- 修改已有模型必须带最新 `expected_revision`；返回 `busy` 时不要循环重提，只轮询已接受的 job。
- `creo_execute_plan` 没有 `mode` 参数；它返回 job，之后用 `creo_get_job` 轮询。
- 自己的几何和规格书对不上时，先拿 `material_delta_mm3` 逐项相加对账，不要先写独立积分器；积分器属于事后核对。

## 按需读取

| 遇到 | 读 |
|---|---|
| 圆角/倒角、退化、`skip_failed`、`edge_filter` | [references/round.md](references/round.md) |
| 草图放哪个面、非基准面高度、任意斜面 | [references/planes.md](references/planes.md) |
| 坐标换算、弧闭合、`symmetric` 深度 | [references/sketch.md](references/sketch.md) |
| 切除方向、`through_all`、`into_material`、`cut_side`、镜像 | [references/cut.md](references/cut.md) |
| 读 job 结果、结果太大、截断 | [references/job_results.md](references/job_results.md) |
| 未归类的新经验、装配矩阵、规格书口径 | [references/lessons.md](references/lessons.md) |

## 经验回写（让本 skill 持续变好）

- **触发**：某一类问题耗时超过 5 分钟，或同一操作失败 2 次以上，任务结束时必须追加一条到 [lessons](references/lessons.md)。
- **格式**：`症状 → 正确做法 → 证据（MCP 版本 / job_id）→ 适用版本`，不写叙述。
- **整理**：同主题条目稳定后并入对应 `references/*.md`，并在 lessons 里标“已并入”；成熟到对所有客户端都适用的，提给维护者转成 `creo_get_recipe` 主题。
- **瘦身**：MCP 修复某个痛点后，把对应绕行做法改成“直接用新参数”或删除，并注明从哪个版本起生效。
