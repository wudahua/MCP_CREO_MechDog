# FEAT-137：creo_capabilities 分页支持 cursor 与 offset:limit 双写法

分类：待规划。P2。

类型：功能

优先级：P2

状态：待规划

目标版本：未排期

来源与关联：`docs/validation/2026-12-10-CREO-0.62.2-退化圆角与放样截面匹配能力缺口.md` B6/P8；关联 BUG-236。

## 问题或目标

已证实现象：references 页 `next_page: "offset:limit"` 时，调用方直接传 `offset:"82:35"` 被拒（`Invalid query cursor`），同一分页协议在 `creo_get_job` 与 `creo_capabilities` 之间不一致，只能猜 `"82,35"` 这类写法。

目标：`creo_capabilities` 同时接受 `offset` 数字、`offset:limit`/`offset,limit` 字符串和 `cursor`；回执 `next_page` 与实际接受写法一致，并保留非法输入的结构化拒绝。

## 范围

- `server_parts/capabilities.py` 与 `capability_pages.py` 的分页契约。
- 不含：改分页大小或缓存策略。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | 单测与 `dev_check.py` | 三种写法均返回同一页；非法 cursor 结构化拒绝 |
| WorkBuddy 黑盒 | 按 `next_page` 原样翻页 | 无 `Invalid query cursor`，页内容与 offset 对齐 |

## 实现与证据

实现：待规划。

验收：未开始。

未测范围：全部。
