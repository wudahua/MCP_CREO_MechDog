# FEAT-136：圆角终止条件/变半径与“按特征取边”选择器

分类：待规划。P2。

类型：功能

优先级：P2

状态：待规划

目标版本：未排期

来源与关联：`docs/validation/2026-12-10-CREO-0.62.2-退化圆角与放样截面匹配能力缺口.md` A7/A5/A3/P8/P10/P11；关联 BUG-265、BUG-266、BUG-267、FEAT-132。

## 问题或目标

已证实现象：
- 负担圆角（blade root fillet）必须在距艉端 10 mm 前停止，当前圆角总会跑穿相邻边界；`RoundOp` 没有 `end_condition`/`stop_at`。
- 没有变半径/`radius_by_point`，过渡区只能手工多段拼接。
- `edge_filter` 只能按长度/曲线类型过滤，不能表达“取某 feature 的边/该 feature 与某面相交的边”。

目标：先查证 `ProRound.h` 的终止条件与变半径元素（`PRO_E_RNDCH_END_*`/`RADIUS_TYPE_*`），接入 `stop_at`（点/面/边）与按参数变半径；新增 `feature_edges` 选择器（按特征标签 + 可选相邻面过滤）。需先做参照特征取样，避免凭记忆写元素。

## 范围

- `RoundOp` schema、原生圆角元素树、geometry_selectors（feature_edges）。
- 不含：自动决定终止位置；曲面圆角的全部拓扑组合。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | 单测与 `dev_check.py` | 终止/变半径字段准入明确；feature_edges 多选/歧义诊断完整 |
| 本机 Creo 10 | P11 根部 R2.667 停在距艉端 10 mm；变半径样例 | 特征 ACTIVE、停止位置与半径序列符合输入、保存重载通过 |

## 实现与证据

实现：待规划。

验收：未开始。

未测范围：全部。
